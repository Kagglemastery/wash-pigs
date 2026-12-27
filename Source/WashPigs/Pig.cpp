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
	float Radius = 13.f, Rate = 12.f, Undercut = 1.f, Halo = 1.5f, Rinse = 9.f, Hard = 0.25f, Need = 0.5f, Grain = 0.6f, Clumps = 0.3f, Drain = 0.93f, Baked = 0.3f, Torn = 0.6f, Done = 0.85f;
	FAutoConsoleVariableRef CRadius(TEXT("wash.Radius"), Radius, TEXT("Half width of the scoured lane, cm"));
	FAutoConsoleVariableRef CRate(TEXT("wash.Rate"), Rate, TEXT("Washing per second"));
	FAutoConsoleVariableRef CUndercut(TEXT("wash.Undercut"), Undercut, TEXT("Extra rate next to clean skin"));
	FAutoConsoleVariableRef CHalo(TEXT("wash.Halo"), Halo, TEXT("Washing per second by the splash around the jet"));
	FAutoConsoleVariableRef CHard(TEXT("wash.Hard"), Hard, TEXT("Share of the stroke at full strength"));
	FAutoConsoleVariableRef CNeed(TEXT("wash.Need"), Need, TEXT("Washing the thinnest mud needs"));
	FAutoConsoleVariableRef CGrain(TEXT("wash.Grain"), Grain, TEXT("Extra washing the bristle clumps need"));
	FAutoConsoleVariableRef CClumps(TEXT("wash.Clumps"), Clumps, TEXT("Extra washing caked spots need"));
	FAutoConsoleVariableRef CBaked(TEXT("wash.Baked"), Baked, TEXT("How much longer baked-on islands hold out"));
	FAutoConsoleVariableRef CRinse(TEXT("wash.Rinse"), Rinse, TEXT("Washing per second by the splash where most of the skin is bare already, so no spots are left"));
	FAutoConsoleVariableRef CTorn(TEXT("wash.Torn"), Torn, TEXT("How much longer some clumps hold than their neighbors: tears the edge of a lane"));
	FAutoConsoleVariableRef CDone(TEXT("wash.Done"), Done, TEXT("Clean share at which the last mud lets go by itself"));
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
	// No two the same size: pigs of one age still differ by a hand in length.
	Size *= Random.FRandRange(0.91f, 1.05f);
	SetActorScale3D(FVector(Size));
	Mesh->SetSkinnedAssetAndUpdate(Load<USkeletalMesh>(Shape ? *FString::Printf(TEXT("/Game/Pig/SK_Pig_%d"), Shape) : TEXT("/Game/Pig/SK_Pig")));
	Mesh->SetMaterial(0, Load<UMaterialInterface>(TEXT("/Game/Materials/M_Pig")));
	Mesh->SetAnimInstanceClass(UPigAnim::StaticClass());
	if (UPigAnim* Anim = Cast<UPigAnim>(Mesh->GetAnimInstance()))
	{
		for (const TCHAR* Name : { TEXT("Idle"), TEXT("Walk"), TEXT("Sniff") })
		{
			Anim->Clips.Add(Load<UAnimSequence>(*FString::Printf(TEXT("/Game/Pig/A_Pig_%s"), Name)));
		}
	}
	Paint->CleanAt = 0.8f * GetToughest();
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
		M->SetScalarParameterValue(TEXT("Torn"), Tune::Torn);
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
	if (bWanders && !bHold && Roll < 0.35f)
	{
		Goal = FVector2D(Random.FRandRange(Bounds.Min.X, Bounds.Max.X), Random.FRandRange(Bounds.Min.Y, Bounds.Max.Y));
		Enter(EPigClip::Walk, Random.FRandRange(2.f, 6.f));
	}
	else if (Roll < 0.65f)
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
	const float Top = WalkSpeed * Size;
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
	SinceHead += DeltaTime;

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
		if (StateLeft < 0.f)
		{
			PickNext();
		}
	}

	for (int32 i = 0; i < int32(EPigClip::Num); ++i)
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
		static const float Lengths[] = { 6.f, 32.f / 30.f, 5.f };
		if (i == int32(EPigClip::Idle) || i == int32(EPigClip::Walk))
		{
			Pose.Time[i] = FMath::Fmod(Pose.Time[i], Lengths[i]);
		}
		else
		{
			Pose.Time[i] = FMath::Min(Pose.Time[i], Lengths[i] - 0.001f);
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

	// Look around.
	LookLeft -= DeltaTime;
	if (LookLeft < 0.f)
	{
		LookLeft = Random.FRandRange(0.5f, 2.8f);
		LookYaw = Random.FRandRange(-34.f, 34.f);
		LookPitch = Random.FRandRange(-10.f, 14.f);
	}
	// Only water on the head bothers a pig. The body is washed without it taking notice.
	const float HeadWet = FMath::Clamp(1.f - SinceHead / 0.3f, 0.f, 1.f);
	const float Free = State == EPigClip::Sniff ? 0.25f : 1.f;
	ReactRest -= DeltaTime;
	ReactWait -= DeltaTime;
	const bool bReact = ReactHold > 0.f && ReactWait < 0.f;
	if (bReact)
	{
		ReactHold -= DeltaTime;
		if (ReactHold <= 0.f && Random.FRand() < 0.45f)
		{
			// Nearly half the time the head stays where it went.
			LookYaw = 0.6f * ReactYaw;
			LookPitch = 0.4f * ReactPitch;
			LookLeft = Random.FRandRange(1.f, 2.f);
		}
	}
	Finish(DeltaTime);
	ShakeHead(DeltaTime);
	const float Shaking = ShakeTime > 0.f && ShakeTime < ShakeLength ? FMath::Min(1.f, ShakeTime / 0.1f) : 0.f;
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
	const float Clock = GetWorld()->GetTimeSeconds();
	const float Tremble = Pose.HeadRoll / 45.f;

	// Muscles move the head quickly and stop it softly.
	Pose.HeadYaw = HeadYawS.Step(bReact ? ReactYaw : LookYaw * Free, bReact ? 2.4f : 1.3f, 0.76f, DeltaTime);
	Pose.HeadPitch = HeadPitchS.Step((bReact ? ReactPitch : LookPitch * Free) + 20.f * Shaking + Stride * 2.5f * FMath::Sin(2.f * Beat), bReact || Shaking > 0.f ? 2.4f : 1.3f, 0.76f, DeltaTime);
	Pose.SpineYaw = SpineS.Step(TurnRate * 0.55f + Stride * 2.f * FMath::Sin(Beat), 1.1f, 0.8f, DeltaTime);
	// The trunk sways over its feet as weight moves from side to side.
	const float Shift = 1.1f * FMath::PerlinNoise1D(Clock * 0.35f + Random.GetInitialSeed() % 97);
	Pose.Roll = RollS.Step(Shift - Side * 0.02f + Stride * 1.6f * FMath::Sin(Beat), 1.6f, 0.6f, DeltaTime);
	Pose.BellySway = SwayS.Step(-Pose.Roll * 0.5f - Side * 0.012f, 2.6f, 0.5f, DeltaTime);

	EarTimer -= DeltaTime * (State == EPigClip::Sniff ? 0.2f : 1.f + 0.6f * HeadWet);
	if (EarTimer < 0.f)
	{
		EarTimer = Random.FRandRange(0.3f, 1.6f);
		(Random.FRand() < 0.5f ? EarL : EarR).V -= Random.FRandRange(300.f, 700.f);
	}
	// Ears are floppy: they trail behind head turns, bob with every step and fly about in a shake.
	const float Bob = Stride * 7.f * FMath::Sin(2.f * Beat + 0.8f) - Forward * 0.03f;
	Pose.LeftEar = FMath::Clamp(EarL.Step(12.f * HeadWet + Bob, 3.4f, 0.22f, DeltaTime), -55.f, 45.f);
	Pose.RightEar = FMath::Clamp(EarR.Step(12.f * HeadWet + Bob, 3.7f, 0.22f, DeltaTime), -55.f, 45.f);
	const float Trail = FMath::Clamp(-HeadYawS.V * 0.05f - Side * 0.03f, -30.f, 30.f);
	Pose.LeftEarSide = FMath::Clamp(EarSideL.Step(Trail + Tremble * 32.f, 3.1f, 0.2f, DeltaTime), -50.f, 50.f);
	Pose.RightEarSide = FMath::Clamp(EarSideR.Step(Trail + Tremble * 32.f, 3.3f, 0.2f, DeltaTime), -50.f, 50.f);
	// The tail swings in short bouts of its own, wet or dry.
	TailRest -= DeltaTime;
	TailTime += DeltaTime;
	if (TailRest < 0.f)
	{
		TailRest = Random.FRandRange(4.f, 26.f);
		TailTime = 0.f;
		TailLength = Random.FRand() < 0.8f ? Random.FRandRange(0.5f, 2.5f) : Random.FRandRange(4.f, 6.f);
	}
	const float Swing = TailTime < TailLength ? 34.f * FMath::Sin(TailTime * 2.f * UE_PI / 0.36f) : 5.f * FMath::Sin(Clock * 1.3f + Random.GetInitialSeed() % 7);
	Pose.Tail = TailS.Step(Swing - Side * 0.05f, 4.5f, 0.6f, DeltaTime);
	Pose.TailLift = TailLiftS.Step(Stride * 6.f * FMath::Sin(2.f * Beat), 2.2f, 0.4f, DeltaTime);

	// Eyes: a quick blink now and then, and shut against water on the head.
	BlinkIn -= DeltaTime;
	BlinkTime += DeltaTime;
	if (BlinkIn < 0.f)
	{
		BlinkIn = Random.FRandRange(1.5f, 7.f);
		BlinkTime = 0.f;
	}
	const float Blink = HeadWet > 0.f || BlinkTime < 0.13f ? 1.f : 0.f;
	Shut = FMath::FInterpConstantTo(Shut, Blink, DeltaTime, Blink > Shut ? 14.f : 7.f);

	// Belly, jowls and hams sway heavily. The skin dents under the jet and is flat again a tenth of a second later.
	const float Breath = 0.35f * FMath::Sin(Clock * 2.f + Random.GetInitialSeed() % 11);
	FleshZ.Step(Stride * 0.9f * FMath::Sin(2.f * Beat) + Breath, 3.6f, 0.4f, DeltaTime);
	FleshX.Step(-Side * 0.004f + Tremble * 0.4f, 3.2f, 0.4f, DeltaTime);
	Dent = FMath::FInterpTo(Dent, SinceWater < 0.05f ? 1.f : 0.f, DeltaTime, SinceWater < 0.05f ? 40.f : 20.f);
	if (UMaterialInstanceDynamic* M = Cast<UMaterialInstanceDynamic>(Mesh->GetMaterial(0)))
	{
		const FVector Sideways = GetActorRightVector() * FMath::Clamp(FleshX.X, -3.f, 3.f) + FVector(0, 0, FMath::Clamp(FleshZ.X, -2.f, 2.f));
		M->SetScalarParameterValue(TEXT("Blink"), Shut);
		M->SetVectorParameterValue(TEXT("Flesh"), FLinearColor(Sideways.X, Sideways.Y, Sideways.Z, 0.f));
		M->SetVectorParameterValue(TEXT("DentAt"), FLinearColor(DentAt.X, DentAt.Y, DentAt.Z, Dent));
	}
	if (UPigAnim* Anim = Cast<UPigAnim>(Mesh->GetAnimInstance()))
	{
		Anim->Pose = Pose;
	}

	GruntTimer -= DeltaTime * (1.f + 4.f * HeadWet);
	if (GruntTimer < 0.f)
	{
		GruntTimer = Random.FRandRange(9.f, 40.f);
		Grunt(Random.FRandRange(0.5f, 1.f), Random.FRandRange(0.9f, 1.1f));
	}
}

void APig::Grunt(float Volume, float Pitch)
{
	if (USoundBase* Sound = LoadObject<USoundBase>(nullptr, *FString::Printf(TEXT("/Game/Audio/S_Grunt_%02d"), Random.RandRange(0, 5)), nullptr, LOAD_NoWarn | LOAD_Quiet))
	{
		UGameplayStatics::PlaySoundAtLocation(this, Sound, GetActorLocation() + FVector(0, 0, 60), Volume, Pitch, 0.f,
			LoadObject<USoundAttenuation>(nullptr, TEXT("/Game/Audio/SA_Pen"), nullptr, LOAD_NoWarn | LOAD_Quiet));
	}
}

float APig::GetToughest() const
{
	return (Tune::Need + Tune::Grain + Tune::Clumps) * (1.f + Tune::Baked) * (1.f + Tune::Torn);
}

void APig::Finish(float DeltaTime)
{
	constexpr float Slide = 2.5f;	// seconds
	const int32 Num = Paint->Samples.Num();
	if (Rinsed >= Slide || !Num || Soak < 1.f || (Rinsed == 0.f && GetCleanShare() < Tune::Done))
	{
		return;
	}
	Rinsed += DeltaTime;
	// A few spots each frame, all over the pig in turn. Enough in all for the thickest patch.
	constexpr int32 Each = 40;
	for (int32 i = 0; i < Each; ++i, RinseNext = (RinseNext + 1) % Num)
	{
		FWashBrush B;
		B.Position = Paint->Samples[RinseNext];
		B.Radius = 18.f;
		B.Wash = 1.2f * GetToughest() * DeltaTime / Slide * Num / Each;
		Paint->Paint(B);
	}
}

void APig::ReactToWater(const FVector& Source, bool bNeck)
{
	// Chances, sizes and times are measured from the footage.
	const float Angle = FMath::FindDeltaAngleDegrees(Pose.HeadYaw, FMath::RadiansToDegrees(FMath::Atan2(Source.Y, Source.X)));
	const bool bFront = FMath::Abs(Angle) < 50.f;
	ReactRest = Random.FRandRange(2.f, 3.f);
	if (Random.FRand() > (bNeck ? 0.4f : bFront ? 0.7f : 0.6f))
	{
		return;
	}
	const float Away = !bNeck && bFront ? 0.55f : 0.20f, Toward = !bNeck && bFront ? 0.15f : 0.25f;
	const float Side = Angle >= 0.f ? 1.f : -1.f, Roll = Random.FRand();
	ReactYaw = HeadYawS.X;
	ReactPitch = HeadPitchS.X;
	if (Roll < Away)
	{
		ReactYaw = -Side * Random.FRandRange(38.f, 55.f);
		ReactPitch += Random.FRandRange(0.f, 14.f);
	}
	else if (Roll < Away + Toward)
	{
		ReactYaw = Side * Random.FRandRange(25.f, 45.f);
	}
	else
	{
		// A raised head ducks. A low one can only come up.
		const bool bLift = bNeck || State == EPigClip::Sniff || Random.FRand() < 0.35f;
		ReactPitch = bLift ? Random.FRandRange(24.f, 36.f) : -Random.FRandRange(20.f, 32.f);
	}
	ReactWait = Random.FRandRange(0.06f, 0.2f);
	ReactHold = Random.FRandRange(0.4f, 0.65f);
}

/** Once the head has been washed for a while, the pig may shake it dry: about six half swings in 0.6 s. The feet stay put. */
void APig::ShakeHead(float DeltaTime)
{
	ShakeRest -= DeltaTime;
	ShakeTime += DeltaTime;
	if (HeadSoak > 0.f && SinceHead > 0.4f)
	{
		if (ShakeRest < 0.f && Random.FRand() < (HeadSoak < 0.5f ? 0.05f : 0.25f))
		{
			ShakeRest = Random.FRandRange(6.f, 10.f);
			ShakeTime = -Random.FRandRange(0.f, 0.3f);
			ShakeLength = Random.RandRange(4, 9) / (2.f * 5.7f);
			ShakeSize = Random.FRandRange(24.f, 44.f);
		}
		HeadSoak = 0.f;
	}
	Pose.HeadRoll = 0.f;
	if (ShakeTime > 0.f && ShakeTime < ShakeLength)
	{
		const float Fade = FMath::Clamp((ShakeLength - ShakeTime) / 0.35f, 0.25f, 1.f);
		Pose.HeadRoll = ShakeSize * FMath::Min(1.f, ShakeTime / 0.09f) * Fade * FMath::Sin(ShakeTime * 2.f * UE_PI * 5.7f);
		if (AWashPlayer* Player = Cast<AWashPlayer>(UGameplayStatics::GetPlayerPawn(this, 0)))
		{
			Player->Water->Shed(Mesh->GetSocketLocation(TEXT("head")), FVector(18.f * Size), DeltaTime * 22.f);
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
		B.Wash = (Tune::Halo + Tune::Rinse * FMath::Square(1.f - GetDirtAround(Hit))) * Amount;
		B.Silt = 0.f;
		Paint->Paint(B, true);
		B.Radius /= 2.2f;
	}
	Flow.Land(B.Position, ToRest(Hit.BoneName, Direction, true), Dirt, Amount, Random);
	SinceWater = 0.f;
	Soak += Amount;
	const FVector To = GetActorTransform().InverseTransformVectorNoScale(-Direction);
	DentAt = DentAt.IsZero() || Dent < 0.05f ? B.Position : FMath::Lerp(DentAt, B.Position, 0.5f);
	// The jet is about 12 newtons: nothing to the pig, plenty for an ear or the tail.
	const FVector Kick = -To * Amount * Random.FRandRange(0.2f, 1.8f);
	const FString Bone = Hit.BoneName.ToString();
	const bool bNeck = Bone.StartsWith(TEXT("neck")), bHead = Bone == TEXT("head") || Bone == TEXT("jaw") || Bone.StartsWith(TEXT("ear"));
	if (bHead || bNeck)
	{
		if (SinceHead > 0.3f && ReactRest < 0.f)
		{
			ReactToWater(To, bNeck);
		}
		SinceHead = 0.f;
		HeadSoak += Amount;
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
