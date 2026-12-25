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

/** How the jet takes mud off. Console variables, so that variants can be compared without a build. */
namespace Tune
{
	float Radius = 9.5f, Rate = 300.f, Undercut = 1.f, Halo = 1.5f, Hard = 0.25f, Need = 0.20f, Grain = 1.6f, Clumps = 4.f, Drain = 0.93f, Baked = 2.5f;
	FAutoConsoleVariableRef CRadius(TEXT("wash.Radius"), Radius, TEXT("Half width of the scoured lane, cm"));
	FAutoConsoleVariableRef CRate(TEXT("wash.Rate"), Rate, TEXT("Washing per second"));
	FAutoConsoleVariableRef CUndercut(TEXT("wash.Undercut"), Undercut, TEXT("Extra rate next to clean skin"));
	FAutoConsoleVariableRef CHalo(TEXT("wash.Halo"), Halo, TEXT("Washing per second by the splash around the jet"));
	FAutoConsoleVariableRef CHard(TEXT("wash.Hard"), Hard, TEXT("Share of the stroke at full strength"));
	FAutoConsoleVariableRef CNeed(TEXT("wash.Need"), Need, TEXT("Washing the thinnest mud needs"));
	FAutoConsoleVariableRef CGrain(TEXT("wash.Grain"), Grain, TEXT("Extra washing the bristle clumps need"));
	FAutoConsoleVariableRef CClumps(TEXT("wash.Clumps"), Clumps, TEXT("Extra washing caked spots need"));
	FAutoConsoleVariableRef CBaked(TEXT("wash.Baked"), Baked, TEXT("How much longer baked-on islands hold out"));
	FAutoConsoleVariableRef CDrain(TEXT("wash.Drain"), Drain, TEXT("Share of brown water left after a tenth of a second"));
}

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
	Mesh->SetSkinnedAssetAndUpdate(Load<USkeletalMesh>(Shape ? *FString::Printf(TEXT("/Game/Pig/SK_Pig_%d"), Shape) : TEXT("/Game/Pig/SK_Pig")));
	Mesh->SetMaterial(0, Load<UMaterialInterface>(TEXT("/Game/Materials/M_Pig")));
	Mesh->SetAnimInstanceClass(UPigAnim::StaticClass());
	if (UPigAnim* Anim = Cast<UPigAnim>(Mesh->GetAnimInstance()))
	{
		for (const TCHAR* Name : { TEXT("Idle"), TEXT("Walk"), TEXT("Sniff"), TEXT("Shake") })
		{
			Anim->Clips.Add(Load<UAnimSequence>(*FString::Printf(TEXT("/Game/Pig/A_Pig_%s"), Name)));
		}
	}
	Paint->CleanAt = (Tune::Need + Tune::Grain) * 1.15f;
	Paint->Drain = Tune::Drain;
	Paint->Hard = Tune::Hard;
	Paint->Setup(FIntPoint(1024, 1024), Load<UMaterialInterface>(TEXT("/Game/Materials/M_PigBrush")));
	for (const FVector3f& P : SkinPoints)
	{
		Paint->Samples.Add(FVector(P));
		Paint->SampleWash.Add(StartWash + (Random.FRand() - 0.5f) * Patchiness);
	}
	if (UMaterialInstanceDynamic* M = Mesh->CreateDynamicMaterialInstance(0))
	{
		M->SetTextureParameterValue(TEXT("Wash"), Paint->Target);
		M->SetScalarParameterValue(TEXT("Need"), Tune::Need);
		M->SetScalarParameterValue(TEXT("GrainNeed"), Tune::Grain);
		M->SetScalarParameterValue(TEXT("Clumps"), Tune::Clumps);
		M->SetScalarParameterValue(TEXT("Baked"), Tune::Baked);
		M->SetScalarParameterValue(TEXT("StartWash"), StartWash);
		M->SetScalarParameterValue(TEXT("Patchiness"), Patchiness);
		M->SetScalarParameterValue(TEXT("Seed"), Random.FRandRange(0.f, 100.f));
		M->SetScalarParameterValue(TEXT("Tint"), Tint);
	}
	Pose.Time[0] = Random.FRandRange(0.f, 6.f);
	Pose.Weight[0] = 1.f;
	GruntTimer = Random.FRandRange(2.f, 25.f);
	LastPlace = GetActorLocation();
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

/** Bodies that touch push each other apart, slide and lean. */
void APig::Contact(float DeltaTime)
{
	TArray<FVector2D, TInlineAllocator<3>> Mine, Theirs;
	GetCircles(Mine);
	for (TActorIterator<APig> It(GetWorld()); It; ++It)
	{
		if (*It == this || FVector::DistSquared2D(It->GetActorLocation(), GetActorLocation()) > FMath::Square(220.f))
		{
			continue;
		}
		Theirs.Reset();
		It->GetCircles(Theirs);
		for (const FVector2D& A : Mine)
		{
			for (const FVector2D& B : Theirs)
			{
				const FVector2D To = A - B;
				const float Deep = GetCircleRadius() + It->GetCircleRadius() - To.Size();
				if (Deep > 0.f)
				{
					Push += To.GetSafeNormal() * FMath::Min(Deep, 12.f) * 28.f * DeltaTime;
				}
			}
		}
	}
	if (bHold || !bWanders)
	{
		Push = FVector2D::ZeroVector;
	}
	Push = Push.GetClampedToMaxSize(70.f) * FMath::Exp(-3.5f * DeltaTime);
	// Below this the feet hold and the body only leans.
	if (Push.Size() > 3.f)
	{
		FVector P = GetActorLocation() + FVector(Push, 0.f) * DeltaTime;
		P.X = FMath::Clamp(P.X, Bounds.Min.X, Bounds.Max.X);
		P.Y = FMath::Clamp(P.Y, Bounds.Min.Y, Bounds.Max.Y);
		SetActorLocation(P);
	}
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
		const bool bStep = State == EPigClip::Idle && Push.Size() > 9.f;	// takes small steps when shoved
		const bool bOn = i == int32(bStep ? EPigClip::Walk : State);
		Pose.Weight[i] = FMath::FInterpConstantTo(Pose.Weight[i], bOn ? 1.f : 0.f, DeltaTime, 2.6f);
		float Rate = 1.f;
		if (i == int32(EPigClip::Walk))
		{
			Rate = FMath::Max((Speed + Push.Size()) / (WalkSpeed * Size), 0.15f);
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

	TArray<FSkinFlow::FDrip> Drips;
	Flow.Step(DeltaTime, *Paint, Random, Drips);
	if (Drips.Num())
	{
		if (AWashPlayer* Player = Cast<AWashPlayer>(UGameplayStatics::GetPlayerPawn(this, 0)))
		{
			for (const FSkinFlow::FDrip& D : Drips)
			{
				Player->Water->Drip(Mesh->GetComponentTransform().TransformPosition(D.Position), D.Silt);
			}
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
	Contact(DeltaTime);

	// How the ground carries the body this frame, in the pig's own axes: what every loose part lags behind.
	const FVector2D Velocity = FVector2D(GetActorLocation() - LastPlace) / FMath::Max(DeltaTime, 0.001f);
	LastPlace = GetActorLocation();
	const FVector2D Pull = ((Velocity - LastVelocity) / FMath::Max(DeltaTime, 0.001f)).GetClampedToMaxSize(600.f);
	LastVelocity = Velocity;
	const FVector2D Ahead(GetActorForwardVector()), Right(GetActorRightVector());
	const float Forward = Pull | Ahead, Side = (Pull | Right) + TurnRate * Speed * 0.0175f;
	const float Stride = Pose.Weight[int32(EPigClip::Walk)] * Speed / (WalkSpeed * Size);
	const float Beat = 2.f * UE_PI * Pose.Time[int32(EPigClip::Walk)] / (32.f / 30.f);
	const float ShakeOn = State == EPigClip::Shake && StateLeft > 0.25f && StateLeft < 1.4f ? 1.f : 0.f;
	const float Clock = GetWorld()->GetTimeSeconds();
	const float Tremble = ShakeOn * FMath::Sin(Clock * 2.f * UE_PI * 6.5f);

	// Muscles move the head quickly and stop it softly. Water in the face makes it jerk.
	Pose.HeadYaw = HeadYawS.Step(FMath::Lerp(LookYaw * Free, WaterYaw, Wetting) + Tremble * 16.f, 1.3f + 1.2f * Wetting + 6.f * ShakeOn, 0.72f, DeltaTime);
	Pose.HeadPitch = HeadPitchS.Step(FMath::Lerp(LookPitch * Free, -14.f, Wetting) + Stride * 2.5f * FMath::Sin(2.f * Beat), 1.4f, 0.65f, DeltaTime);
	Pose.Hunch = HunchS.Step(Wetting * 4.f, 1.8f, 0.6f, DeltaTime);
	Pose.SpineYaw = SpineS.Step(TurnRate * 0.55f + Stride * 2.f * FMath::Sin(Beat), 1.1f, 0.8f, DeltaTime);
	// The trunk sways over its feet as weight moves from side to side.
	const float Shift = 1.1f * FMath::PerlinNoise1D(Clock * 0.35f + Random.GetInitialSeed() % 97);
	Pose.Roll = RollS.Step(Shift - Side * 0.02f + Stride * 1.6f * FMath::Sin(Beat) + Tremble * 7.f, 1.6f + 5.f * ShakeOn, 0.35f, DeltaTime);
	Pose.BellySway = SwayS.Step(-Pose.Roll * 0.5f - Side * 0.012f - Tremble * 8.f, 2.6f + 4.f * ShakeOn, 0.18f, DeltaTime);

	EarTimer -= DeltaTime * (1.f + 3.f * Wetting);
	if (EarTimer < 0.f)
	{
		EarTimer = Random.FRandRange(0.5f, 5.f);
		(Random.FRand() < 0.5f ? EarL : EarR).V -= Random.FRandRange(300.f, 700.f);
	}
	// Ears are floppy: they trail behind head turns, bob with every step and fly about in a shake.
	const float Bob = Stride * 7.f * FMath::Sin(2.f * Beat + 0.8f) - Forward * 0.03f;
	Pose.LeftEar = FMath::Clamp(EarL.Step(12.f * Wetting + Bob, 3.4f, 0.22f, DeltaTime), -55.f, 45.f);
	Pose.RightEar = FMath::Clamp(EarR.Step(12.f * Wetting + Bob, 3.7f, 0.22f, DeltaTime), -55.f, 45.f);
	const float Trail = FMath::Clamp(-HeadYawS.V * 0.05f - Side * 0.03f, -30.f, 30.f);
	Pose.LeftEarSide = FMath::Clamp(EarSideL.Step(Trail + Tremble * 32.f, 3.1f, 0.2f, DeltaTime), -50.f, 50.f);
	Pose.RightEarSide = FMath::Clamp(EarSideR.Step(Trail + Tremble * 32.f, 3.3f, 0.2f, DeltaTime), -50.f, 50.f);
	Pose.Tail = TailS.Step(9.f * FMath::Sin(Clock * (3.f + 5.f * Wetting) + Random.GetInitialSeed() % 7) - Side * 0.05f, 2.4f, 0.25f, DeltaTime);
	Pose.TailLift = TailLiftS.Step(Stride * 6.f * FMath::Sin(2.f * Beat) - 10.f * Wetting, 2.2f, 0.25f, DeltaTime);

	// Belly, jowls and hams wobble. The skin dents under the jet and ripples around it.
	const float Breath = 0.35f * FMath::Sin(Clock * 2.f + Random.GetInitialSeed() % 11);
	FleshZ.Step(Stride * 0.9f * FMath::Sin(2.f * Beat) + Breath, 3.6f, 0.14f, DeltaTime);
	FleshX.Step(-Side * 0.004f + Tremble * 2.2f, 3.2f, 0.14f, DeltaTime);
	Dent = FMath::FInterpTo(Dent, Wetting > 0.8f ? 1.f : 0.f, DeltaTime, 9.f);
	if (UMaterialInstanceDynamic* M = Cast<UMaterialInstanceDynamic>(Mesh->GetMaterial(0)))
	{
		const FVector Sideways = GetActorRightVector() * FMath::Clamp(FleshX.X, -3.f, 3.f) + FVector(0, 0, FMath::Clamp(FleshZ.X, -2.f, 2.f));
		M->SetVectorParameterValue(TEXT("Flesh"), FLinearColor(Sideways.X, Sideways.Y, Sideways.Z, 0.f));
		M->SetVectorParameterValue(TEXT("DentAt"), FLinearColor(DentAt.X, DentAt.Y, DentAt.Z, Dent));
	}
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

FVector APig::ToRest(FName Bone, const FVector& World, bool bVector) const
{
	const FReferenceSkeleton& Skeleton = Mesh->GetSkeletalMeshAsset()->GetRefSkeleton();
	int32 Index = Skeleton.FindBoneIndex(Bone);
	const FTransform Now = Index == INDEX_NONE ? Mesh->GetComponentTransform() : Mesh->GetSocketTransform(Bone);
	FTransform Rest = FTransform::Identity;
	for (; Index != INDEX_NONE; Index = Skeleton.GetParentIndex(Index))
	{
		Rest = Rest * Skeleton.GetRefBonePose()[Index];
	}
	return bVector ? Rest.TransformVectorNoScale(Now.InverseTransformVectorNoScale(World)) : Rest.TransformPosition(Now.InverseTransformPosition(World));
}

float APig::GetDirtAt(const FHitResult& Hit) const
{
	const FVector P = FSkinFlow::ToBase(ToRest(Hit.BoneName, Hit.ImpactPoint), Shape);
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

float APig::GetDirtAround(const FHitResult& Hit) const
{
	const FVector P = FSkinFlow::ToBase(ToRest(Hit.BoneName, Hit.ImpactPoint), Shape);
	float Sum = 0.f, Num = 0.f;
	for (int32 i = 0; i < Paint->Samples.Num(); ++i)
	{
		if (FVector::DistSquared(P, Paint->Samples[i]) < FMath::Square(17.f))
		{
			Sum += FMath::Clamp(1.1f - Paint->SampleWash[i], 0.f, 1.f);
			Num += 1.f;
		}
	}
	return Num > 0.f ? FMath::Min(1.f, 1.6f * Sum / Num) : 0.f;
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
	// The jet scours a hard-edged spot no wider than itself. The rest of the work is done by the water running off.
	FVector Normal;
	FWashBrush B;
	const FVector At = FSkinFlow::ToBase(ToRest(Hit.BoneName, Hit.ImpactPoint), Shape);
	B.Position = FSkinFlow::Snap(At, Normal);
	B.Radius = Tune::Radius / Size;
	const float Dirt = GetDirtAt(Hit);
	// Mud next to clean skin has lost its hold and comes off faster.
	B.Wash = Tune::Rate * (1.f + Tune::Undercut * (1.f - Dirt)) * Amount;
	B.Wet = 30.f * Amount;
	B.Silt = -4.f * Amount;
	Paint->Paint(B, true);
	if (Tune::Halo > 0.f)
	{
		B.Radius *= 2.2f;
		B.Wash = Tune::Halo * Amount;
		B.Silt = 0.f;
		Paint->Paint(B, true);
		B.Radius /= 2.2f;
	}
	Flow.Land(B.Position, ToRest(Hit.BoneName, Direction, true), Dirt, Amount, Random);
	SinceWater = 0.f;
	Soaked += Amount;
	Annoyance += Amount * 0.22f;
	const FVector To = GetActorTransform().InverseTransformVectorNoScale(-Direction);
	const bool bHead = Hit.BoneName == TEXT("head") || Hit.BoneName == TEXT("jaw");
	// Turn away when hit in the face, glance back otherwise.
	WaterYaw = (bHead ? -30.f : 22.f) * FMath::Sign(To.Y);
	DentAt = DentAt.IsZero() || Dent < 0.05f ? B.Position : FMath::Lerp(DentAt, B.Position, 0.12f);
	// The jet is about 12 newtons: nothing to the whole pig, plenty for a head, an ear or loose skin.
	const FVector Kick = -To * Amount * Random.FRandRange(0.2f, 1.8f);
	const FString Bone = Hit.BoneName.ToString();
	RollS.V += Kick.Y * 26.f;
	SwayS.V += Kick.Y * 60.f;
	FleshX.V += Kick.Y * 55.f;
	FleshZ.V += Kick.Z * 40.f;
	if (bHead || Bone.StartsWith(TEXT("neck")))
	{
		HeadYawS.V += Kick.Y * 320.f;
		HeadPitchS.V -= Kick.Z * 220.f;
	}
	if (bHead || Bone.StartsWith(TEXT("ear")))
	{
		EarSideL.V += Kick.Y * 2600.f;
		EarSideR.V += Kick.Y * 2600.f;
		EarL.V += Kick.X * 2000.f;
		EarR.V += Kick.X * 2000.f;
	}
	if (Bone.StartsWith(TEXT("tail")))
	{
		TailS.V += Kick.Y * 2500.f;
	}
}
