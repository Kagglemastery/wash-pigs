#include "Pig.h"

#include "Animation/AnimSequence.h"
#include "Components/SkeletalMeshComponent.h"
#include "Engine/SkeletalMesh.h"
#include "Engine/TextureRenderTarget2D.h"
#include "EngineUtils.h"
#include "Kismet/GameplayStatics.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "Sound/SoundBase.h"
#include "WashPaint.h"
#include "WashPlayer.h"
#include "WaterSpray.h"
#include "Sound/SoundAttenuation.h"

namespace
{
	// Rest-pose surface points (cm, Unreal axes) spread evenly over the skin. Written by tools/art/make_fx.py.
	const FVector3f SkinPoints[] = {
#include "PigSamples.inl"
	};
	constexpr float WalkSpeed = 59.7f;	// cm/s at size 1, matches the feet in A_Pig_Walk

	template <typename T>
	T* Load(const TCHAR* Path)
	{
		return LoadObject<T>(nullptr, Path);
	}
}

bool APig::bHold = false;

APig::APig()
{
	PrimaryActorTick.bCanEverTick = true;
	RootComponent = CreateDefaultSubobject<USceneComponent>(TEXT("Root"));
	Mesh = CreateDefaultSubobject<USkeletalMeshComponent>(TEXT("Mesh"));
	Mesh->SetupAttachment(RootComponent);
	Mesh->SetRelativeRotation(FRotator(0, -90, 0));	// modelled facing +Y
	Mesh->SetCollisionEnabled(ECollisionEnabled::QueryOnly);
	Mesh->SetCollisionResponseToAllChannels(ECR_Ignore);
	Mesh->SetCollisionResponseToChannel(ECC_Visibility, ECR_Block);
	Mesh->VisibilityBasedAnimTickOption = EVisibilityBasedAnimTickOption::AlwaysTickPoseAndRefreshBones;
	Mesh->bCastDynamicShadow = true;
	Paint = CreateDefaultSubobject<UWashPaint>(TEXT("Paint"));
}

void APig::BeginPlay()
{
	Super::BeginPlay();
	Random.Initialize(GetTypeHash(GetFName()));
	SetActorScale3D(FVector(Size));
	Mesh->SetSkinnedAssetAndUpdate(Load<USkeletalMesh>(TEXT("/Game/Pig/SK_Pig")));
	Mesh->SetMaterial(0, Load<UMaterialInterface>(TEXT("/Game/Materials/M_Pig")));
	Mesh->SetAnimInstanceClass(UPigAnim::StaticClass());
	if (UPigAnim* Anim = Cast<UPigAnim>(Mesh->GetAnimInstance()))
	{
		for (const TCHAR* Name : { TEXT("Idle"), TEXT("Walk"), TEXT("Sniff"), TEXT("Shake") })
		{
			Anim->Clips.Add(Load<UAnimSequence>(*FString::Printf(TEXT("/Game/Pig/A_Pig_%s"), Name)));
		}
	}
	Paint->Setup(FIntPoint(1024, 1024), Load<UMaterialInterface>(TEXT("/Game/Materials/M_PigBrush")));
	for (const FVector3f& P : SkinPoints)
	{
		Paint->Samples.Add(FVector(P));
		Paint->SampleWash.Add(StartWash + (Random.FRand() - 0.5f) * Patchiness);
	}
	if (UMaterialInstanceDynamic* M = Mesh->CreateDynamicMaterialInstance(0))
	{
		M->SetTextureParameterValue(TEXT("Wash"), Paint->Target);
		M->SetScalarParameterValue(TEXT("StartWash"), StartWash);
		M->SetScalarParameterValue(TEXT("Patchiness"), Patchiness);
		M->SetScalarParameterValue(TEXT("Seed"), Random.FRandRange(0.f, 100.f));
		M->SetScalarParameterValue(TEXT("Tint"), Tint);
	}
	Pose.Time[0] = Random.FRandRange(0.f, 6.f);
	Pose.Weight[0] = 1.f;
	GruntTimer = Random.FRandRange(2.f, 25.f);
	Enter(EPigClip::Idle, Random.FRandRange(1.f, 9.f));
}

void APig::Enter(EPigClip Next, float Seconds)
{
	if (Next != State && Next != EPigClip::Idle && Next != EPigClip::Walk)
	{
		Pose.Time[int32(Next)] = 0.f;
	}
	State = Next;
	StateLeft = Seconds;
	Blocked = 0.f;
}

void APig::PickNext()
{
	const float Roll = Random.FRand();
	if (bWanders && !bHold && Roll < 0.62f)
	{
		Goal = FVector2D(Random.FRandRange(Bounds.Min.X, Bounds.Max.X), Random.FRandRange(Bounds.Min.Y, Bounds.Max.Y));
		Enter(EPigClip::Walk, Random.FRandRange(2.f, 6.f));
	}
	else if (Roll < 0.60f)
	{
		Enter(EPigClip::Sniff, 5.f);
	}
	else
	{
		Enter(EPigClip::Idle, Random.FRandRange(1.5f, 6.f));
	}
}

void APig::GetCircles(TArray<FVector2D, TInlineAllocator<3>>& Out) const
{
	const FVector F = GetActorForwardVector(), P = GetActorLocation();
	for (const float D : { 58.f, 14.f, -33.f })
	{
		Out.Add(FVector2D(P + F * D * Size));
	}
}

/** Walk towards the goal along an arc, steering round pigs, walls and the player. False when stuck. */
bool APig::Move(float DeltaTime)
{
	const FVector2D Here(GetActorLocation()), Forward(GetActorForwardVector());
	TArray<FVector2D, TInlineAllocator<3>> Mine;
	GetCircles(Mine);
	const FVector2D Nose = Mine[0] + Forward * 25.f * Size;
	FVector2D Want = (Goal - Here).GetSafeNormal();
	float Room = 1.f;
	const auto Avoid = [&](const FVector2D& P, float Radius)
	{
		const FVector2D To = P - Nose;
		const float Gap = To.Size() - Radius - GetCircleRadius();
		if (Gap < 60.f && (To | Forward) > -10.f)
		{
			const float Push = 1.f - FMath::Clamp(Gap / 60.f, 0.f, 1.f);
			const float Side = (To ^ Forward) >= 0.f ? 1.f : -1.f;
			Want += (FVector2D(-Forward.Y, Forward.X) * Side * 1.4f - To.GetSafeNormal() * 0.6f) * Push;
			if ((To.GetSafeNormal() | Forward) > 0.45f)
			{
				Room = FMath::Min(Room, FMath::Clamp((Gap - 3.f) / 25.f, 0.f, 1.f));
			}
		}
	};
	for (TActorIterator<APig> It(GetWorld()); It; ++It)
	{
		if (*It != this)
		{
			TArray<FVector2D, TInlineAllocator<3>> Theirs;
			It->GetCircles(Theirs);
			for (const FVector2D& P : Theirs)
			{
				Avoid(P, It->GetCircleRadius());
			}
		}
	}
	if (const APawn* Player = UGameplayStatics::GetPlayerPawn(this, 0))
	{
		Avoid(FVector2D(Player->GetActorLocation()), 30.f);
	}
	const FVector2D Ahead = Nose + Forward * 20.f;
	const auto Wall = [&](float Gap, const FVector2D& Normal)
	{
		if (Gap < 35.f)
		{
			Want += Normal * 2.f * (1.f - Gap / 35.f);
			Room = FMath::Min(Room, FMath::Clamp((Gap + 15.f) / 20.f, 0.f, 1.f));
		}
	};
	Wall(Ahead.X - Bounds.Min.X, FVector2D(1, 0));
	Wall(Bounds.Max.X - Ahead.X, FVector2D(-1, 0));
	Wall(Ahead.Y - Bounds.Min.Y, FVector2D(0, 1));
	Wall(Bounds.Max.Y - Ahead.Y, FVector2D(0, -1));

	const float Error = FMath::FindDeltaAngleDegrees(GetActorRotation().Yaw, FMath::RadiansToDegrees(FMath::Atan2(Want.Y, Want.X)));
	const float Top = WalkSpeed * Size * (1.f + 0.5f * Annoyance);
	Speed = FMath::FInterpTo(Speed, Top * Room, DeltaTime, 3.f);
	TurnRate = FMath::FInterpTo(TurnRate, FMath::Clamp(Error * 1.5f, -42.f, 42.f) * (0.25f + 0.75f * Speed / Top), DeltaTime, 4.f);
	SetActorRotation(FRotator(0, GetActorRotation().Yaw + TurnRate * DeltaTime, 0));
	SetActorLocation(GetActorLocation() + GetActorForwardVector() * Speed * DeltaTime);
	Blocked = Room < 0.15f ? Blocked + DeltaTime : 0.f;
	return Blocked < 1.2f && FVector2D::Distance(Here, Goal) > 40.f;
}

void APig::Tick(float DeltaTime)
{
	Super::Tick(DeltaTime);
	StateLeft -= DeltaTime;
	SinceWater += DeltaTime;
	Annoyance = FMath::Max(0.f, Annoyance - DeltaTime * (SinceWater > 1.f ? 0.25f : 0.f));

	if (State == EPigClip::Walk)
	{
		if (!Move(DeltaTime) || StateLeft < 0.f)
		{
			Enter(EPigClip::Idle, Random.FRandRange(2.f, 7.f));
		}
	}
	else
	{
		Speed = FMath::FInterpTo(Speed, 0.f, DeltaTime, 6.f);
		TurnRate = FMath::FInterpTo(TurnRate, 0.f, DeltaTime, 4.f);
		if (Speed > 1.f)
		{
			SetActorLocation(GetActorLocation() + GetActorForwardVector() * Speed * DeltaTime);
		}
		if (Annoyance >= 1.f && bWanders && !bHold)
		{
			// Had enough: walk off, away from the player.
			const APawn* Player = UGameplayStatics::GetPlayerPawn(this, 0);
			const FVector2D Away = Player ? FVector2D(GetActorLocation() - Player->GetActorLocation()).GetSafeNormal() : FVector2D(GetActorForwardVector());
			Goal = FVector2D(GetActorLocation()) + Away.GetRotated(Random.FRandRange(-70.f, 70.f)) * 260.f;
			Goal.X = FMath::Clamp(Goal.X, Bounds.Min.X + 40, Bounds.Max.X - 40);
			Goal.Y = FMath::Clamp(Goal.Y, Bounds.Min.Y + 40, Bounds.Max.Y - 40);
			Annoyance = 0.6f;
			Enter(EPigClip::Walk, 5.f);
		}
		else if (Soaked > 1.5f && SinceWater > 1.4f)
		{
			Soaked = 0.f;
			Enter(EPigClip::Shake, 1.6f);
		}
		else if (StateLeft < 0.f)
		{
			PickNext();
		}
	}

	for (int32 i = 0; i < 4; ++i)
	{
		const bool bOn = i == int32(State);
		Pose.Weight[i] = FMath::FInterpConstantTo(Pose.Weight[i], bOn ? 1.f : 0.f, DeltaTime, 2.6f);
		float Rate = 1.f;
		if (i == int32(EPigClip::Walk))
		{
			Rate = FMath::Max(Speed / (WalkSpeed * Size), 0.15f);
		}
		Pose.Time[i] += DeltaTime * (i == int32(EPigClip::Idle) ? 1.6f : Rate);
		static const float Lengths[] = { 6.f, 32.f / 30.f, 5.f, 1.6f };
		if (i == int32(EPigClip::Idle) || i == int32(EPigClip::Walk))
		{
			Pose.Time[i] = FMath::Fmod(Pose.Time[i], Lengths[i]);
		}
		else
		{
			Pose.Time[i] = FMath::Min(Pose.Time[i], Lengths[i] - 0.001f);
		}
	}

	if (State == EPigClip::Shake && StateLeft > 0.3f && StateLeft < 1.4f)
	{
		if (AWashPlayer* Player = Cast<AWashPlayer>(UGameplayStatics::GetPlayerPawn(this, 0)))
		{
			Player->Water->Shed(GetActorLocation() + FVector(0, 0, 48.f * Size), FVector(60, 60, 26) * Size, DeltaTime * 22.f);
		}
	}

	// Look around, or flinch from the water.
	LookLeft -= DeltaTime;
	if (LookLeft < 0.f)
	{
		LookLeft = Random.FRandRange(0.5f, 2.8f);
		LookYaw = Random.FRandRange(-34.f, 34.f);
		LookPitch = Random.FRandRange(-10.f, 14.f);
	}
	const float Wetting = FMath::Clamp(1.f - SinceWater / 0.5f, 0.f, 1.f);
	const float Free = State == EPigClip::Sniff || State == EPigClip::Shake ? 0.25f : 1.f;
	Pose.HeadYaw = FMath::FInterpTo(Pose.HeadYaw, FMath::Lerp(LookYaw * Free, WaterYaw, Wetting), DeltaTime, 4.5f);
	Pose.HeadPitch = FMath::FInterpTo(Pose.HeadPitch, FMath::Lerp(LookPitch * Free, -14.f, Wetting), DeltaTime, 3.f);
	Pose.Hunch = FMath::FInterpTo(Pose.Hunch, Wetting * 4.f, DeltaTime, 5.f);
	Pose.SpineYaw = FMath::FInterpTo(Pose.SpineYaw, TurnRate * 0.55f, DeltaTime, 4.f);
	EarTimer -= DeltaTime * (1.f + 3.f * Wetting);
	if (EarTimer < 0.f)
	{
		EarTimer = Random.FRandRange(0.5f, 5.f);
		EarPulse = 1.f;
		bLeftEar = Random.FRand() < 0.5f;
	}
	EarPulse = FMath::Max(0.f, EarPulse - DeltaTime * 4.f);
	const float Flick = -26.f * FMath::Sin(EarPulse * UE_PI) + 14.f * Wetting;
	Pose.LeftEar = bLeftEar ? Flick : 14.f * Wetting;
	Pose.RightEar = bLeftEar ? 14.f * Wetting : Flick;
	Pose.Tail = 9.f * FMath::Sin(GetWorld()->GetTimeSeconds() * (3.f + 5.f * Wetting) + Random.GetInitialSeed() % 7);
	if (UPigAnim* Anim = Cast<UPigAnim>(Mesh->GetAnimInstance()))
	{
		Anim->Pose = Pose;
	}

	GruntTimer -= DeltaTime * (1.f + 4.f * Wetting);
	if (GruntTimer < 0.f)
	{
		GruntTimer = Random.FRandRange(9.f, 40.f);
		if (USoundBase* Grunt = LoadObject<USoundBase>(nullptr, *FString::Printf(TEXT("/Game/Audio/S_Grunt_%02d"), Random.RandRange(0, 5)), nullptr, LOAD_NoWarn | LOAD_Quiet))
		{
			UGameplayStatics::PlaySoundAtLocation(this, Grunt, GetActorLocation() + FVector(0, 0, 60), Random.FRandRange(0.5f, 1.f), Random.FRandRange(0.9f, 1.1f), 0.f,
				LoadObject<USoundAttenuation>(nullptr, TEXT("/Game/Audio/SA_Pen"), nullptr, LOAD_NoWarn | LOAD_Quiet));
		}
	}
}

FVector APig::ToRest(FName Bone, const FVector& World) const
{
	const FReferenceSkeleton& Skeleton = Mesh->GetSkeletalMeshAsset()->GetRefSkeleton();
	int32 Index = Skeleton.FindBoneIndex(Bone);
	if (Index == INDEX_NONE)
	{
		return Mesh->GetComponentTransform().InverseTransformPosition(World);
	}
	const FVector Local = Mesh->GetSocketTransform(Bone).InverseTransformPosition(World);
	FTransform Rest = FTransform::Identity;
	for (; Index != INDEX_NONE; Index = Skeleton.GetParentIndex(Index))
	{
		Rest = Rest * Skeleton.GetRefBonePose()[Index];
	}
	return Rest.TransformPosition(Local);
}

float APig::GetDirtAt(const FHitResult& Hit) const
{
	const FVector P = ToRest(Hit.BoneName, Hit.ImpactPoint);
	float Best = TNumericLimits<float>::Max(), Wash = 1.f;
	for (int32 i = 0; i < Paint->Samples.Num(); ++i)
	{
		const float D = FVector::DistSquared(P, Paint->Samples[i]);
		if (D < Best)
		{
			Best = D;
			Wash = Paint->SampleWash[i];
		}
	}
	return FMath::Clamp(1.1f - Wash, 0.f, 1.f);
}

void APig::SetStartWash(float Wash)
{
	for (float& S : Paint->SampleWash)
	{
		S += Wash - StartWash;
	}
	StartWash = Wash;
	if (UMaterialInstanceDynamic* M = Cast<UMaterialInstanceDynamic>(Mesh->GetMaterial(0)))
	{
		M->SetScalarParameterValue(TEXT("StartWash"), StartWash);
	}
}

float APig::GetCleanShare() const
{
	return Paint->GetCleanShare();
}

void APig::OnWater(const FHitResult& Hit, const FVector& Direction, float Amount)
{
	Paint->Paint(ToRest(Hit.BoneName, Hit.ImpactPoint), 21.f / Size, 2.9f * Amount);
	SinceWater = 0.f;
	Soaked += Amount;
	Annoyance += Amount * 0.22f;
	const FVector To = GetActorTransform().InverseTransformVectorNoScale(-Direction);
	const bool bHead = Hit.BoneName == TEXT("head") || Hit.BoneName == TEXT("jaw");
	// Turn away when hit in the face, glance back otherwise.
	WaterYaw = (bHead ? -30.f : 22.f) * FMath::Sign(To.Y);
}
