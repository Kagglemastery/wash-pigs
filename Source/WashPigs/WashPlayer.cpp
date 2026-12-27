#include "WashPlayer.h"

#include "Camera/CameraComponent.h"
#include "Components/AudioComponent.h"
#include "Components/SkeletalMeshComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Dom/JsonObject.h"
#include "Engine/StaticMesh.h"
#include "EngineUtils.h"
#include "GameFramework/PlayerController.h"
#include "GameFramework/WorldSettings.h"
#include "InputKeyEventArgs.h"
#include "HAL/PlatformMisc.h"
#include "Kismet/GameplayStatics.h"
#include "Kismet/KismetSystemLibrary.h"
#include "Misc/App.h"
#include "Misc/CommandLine.h"
#include "Misc/FileHelper.h"
#include "Misc/Parse.h"
#include "Pen.h"
#include "Pig.h"
#include "Serialization/JsonReader.h"
#include "Serialization/JsonSerializer.h"
#include "Sound/SoundAttenuation.h"
#include "Sound/SoundBase.h"
#include "UnrealClient.h"
#include "WaterSpray.h"

AWashPlayer::AWashPlayer()
{
	PrimaryActorTick.bCanEverTick = true;
	PrimaryActorTick.TickGroup = TG_PostPhysics;
	RootComponent = CreateDefaultSubobject<USceneComponent>(TEXT("Root"));
	Camera = CreateDefaultSubobject<UCameraComponent>(TEXT("Camera"));
	Camera->SetupAttachment(RootComponent);
	Camera->SetFieldOfView(66.f);
	// Draw a little past the frame and crop it, so a pan does not reveal unfinished pixels along the edge.
	Camera->SetOverscan(0.04f);
	Camera->SetCropOverscan(true);
	Hose = CreateDefaultSubobject<UStaticMeshComponent>(TEXT("Hose"));
	Hose->SetupAttachment(RootComponent);
	Hose->SetUsingAbsoluteLocation(true);
	Hose->SetUsingAbsoluteRotation(true);
	Hose->SetCollisionEnabled(ECollisionEnabled::NoCollision);
	Water = CreateDefaultSubobject<UWaterSpray>(TEXT("Water"));
	Water->SetupAttachment(RootComponent);
	SpraySound = CreateDefaultSubobject<UAudioComponent>(TEXT("SpraySound"));
	SpraySound->SetupAttachment(Hose);
	SpraySound->bAutoActivate = false;
	const auto Add = [this](const TCHAR* Name)
	{
		UAudioComponent* Sound = CreateDefaultSubobject<UAudioComponent>(Name);
		Sound->SetupAttachment(RootComponent);
		Sound->SetUsingAbsoluteLocation(true);
		Sound->bAutoActivate = false;
		return Sound;
	};
	SkinSound = Add(TEXT("SkinSound"));
	MudSound = Add(TEXT("MudSound"));
	FloorSound = Add(TEXT("FloorSound"));
	BarnSound = Add(TEXT("BarnSound"));
}

void AWashPlayer::BeginPlay()
{
	Super::BeginPlay();
	Hose->SetStaticMesh(LoadObject<UStaticMesh>(nullptr, TEXT("/Game/Pen/SM_HoseNozzle")));
	USoundAttenuation* Pen = LoadObject<USoundAttenuation>(nullptr, TEXT("/Game/Audio/SA_Pen"), nullptr, LOAD_NoWarn | LOAD_Quiet);
	const auto Start = [Pen](UAudioComponent* Sound, const TCHAR* Path, bool bPlaced, float Volume)
	{
		if (USoundBase* Loop = LoadObject<USoundBase>(nullptr, Path, nullptr, LOAD_NoWarn | LOAD_Quiet))
		{
			Sound->SetSound(Loop);
			Sound->AttenuationSettings = bPlaced ? Pen : nullptr;
			Sound->bAllowSpatialization = bPlaced;
			Sound->SetVolumeMultiplier(Volume);
			Sound->Play(FMath::FRandRange(0.f, 5.f));
		}
	};
	Start(SpraySound, TEXT("/Game/Audio/S_Spray"), true, 0.001f);
	Start(SkinSound, TEXT("/Game/Audio/S_HitSkin"), true, 0.001f);
	Start(MudSound, TEXT("/Game/Audio/S_HitMud"), true, 0.001f);
	Start(FloorSound, TEXT("/Game/Audio/S_HitFloor"), true, 0.001f);
	Start(BarnSound, TEXT("/Game/Audio/S_Barn"), false, 1.f);
	Feet = GetActorLocation();
	Feet.Z = 0.f;
	Aim = Facing = View = HoseAim = FRotator(-20.f, GetActorRotation().Yaw, 0.f);
}

void AWashPlayer::ReadInput(float DeltaTime)
{
	APlayerController* PC = Cast<APlayerController>(GetController());
	if (!PC)
	{
		return;
	}
	float X = 0.f, Y = 0.f;
	PC->GetInputMouseDelta(X, Y);
	Aim.Yaw += X * 1.6f + PC->GetInputAnalogKeyState(EKeys::Gamepad_RightX) * 110.f * DeltaTime;
	Aim.Pitch = FMath::Clamp(Aim.Pitch + Y * 1.6f + PC->GetInputAnalogKeyState(EKeys::Gamepad_RightY) * 80.f * DeltaTime, -75.f, 35.f);
	// The hose swings freely inside the picture. The phone follows once it nears the edge, and slowly settles on it.
	const float YawGap = FMath::FindDeltaAngleDegrees(Facing.Yaw, Aim.Yaw), PitchGap = Aim.Pitch - Facing.Pitch;
	const float Settle = 1.f - FMath::Exp(-0.95f * DeltaTime);
	Facing.Yaw += YawGap - FMath::Clamp(YawGap, -12.f, 12.f) + FMath::Clamp(YawGap, -12.f, 12.f) * Settle;
	Facing.Pitch += PitchGap - FMath::Clamp(PitchGap, -7.f, 7.f) + FMath::Clamp(PitchGap, -7.f, 7.f) * Settle;
	const auto Key = [PC](const FKey& Plus, const FKey& Minus) { return float(PC->IsInputKeyDown(Plus)) - float(PC->IsInputKeyDown(Minus)); };
	FVector Move(Key(EKeys::W, EKeys::S) + PC->GetInputAnalogKeyState(EKeys::Gamepad_LeftY), Key(EKeys::D, EKeys::A) + PC->GetInputAnalogKeyState(EKeys::Gamepad_LeftX), 0.f);
	Move = FRotator(0, Facing.Yaw, 0).RotateVector(Move.GetClampedToMaxSize(1.f)) * 125.f;
	Velocity = FMath::VInterpTo(Velocity, Move, DeltaTime, 6.f);
	bSpray = PC->IsInputKeyDown(EKeys::LeftMouseButton) || PC->GetInputAnalogKeyState(EKeys::Gamepad_RightTriggerAxis) > 0.2f;
	if (PC->WasInputKeyJustPressed(EKeys::Escape))
	{
		UKismetSystemLibrary::QuitGame(this, PC, EQuitPreference::Quit, false);
	}
}

/** Slide round pigs instead of walking through them. */
void AWashPlayer::KeepOffPigs()
{
	for (TActorIterator<APig> It(GetWorld()); It; ++It)
	{
		TArray<FVector2D, TInlineAllocator<3>> Circles;
		It->GetCircles(Circles);
		for (const FVector2D& C : Circles)
		{
			const FVector2D Away = FVector2D(Feet) - C;
			const float Gap = Away.Size() - It->GetCircleRadius() - 24.f;
			if (Gap < 0.f)
			{
				const FVector2D Push = Away.GetSafeNormal() * -Gap;
				Feet += FVector(Push.X, Push.Y, 0.f);
			}
		}
	}
	Feet.X = FMath::Clamp(Feet.X, Bounds.Min.X, Bounds.Max.X);
	Feet.Y = FMath::Clamp(Feet.Y, Bounds.Min.Y, Bounds.Max.Y);
}

void AWashPlayer::Drive(const FVector& Eye, const FVector& LookAt, const FVector& AimAt, bool bSprayNow, bool bCut)
{
	bScripted = true;
	bSpray = bSprayNow;
	ScriptEye = Eye;
	Facing = (LookAt - Eye).Rotation();
	Aim = (AimAt - Eye).Rotation();
	if (bCut)
	{
		View = Facing;
		Swing = FVector2D::ZeroVector;
		Lean = 0.f;
		HoseAim = Aim;
	}
}

void AWashPlayer::SetCine(const FCine& Settings)
{
	Cine = Settings;
	Hose->SetVisibility(!Cine.bOn);
	Camera->SetFieldOfView(Cine.bOn ? Cine.Fov : 66.f);
	FPostProcessSettings& Lens = Camera->PostProcessSettings;
	Lens.bOverride_DepthOfFieldFstop = Lens.bOverride_DepthOfFieldFocalDistance = Lens.bOverride_DepthOfFieldSensorWidth = Cine.bOn;
	Lens.DepthOfFieldFstop = Cine.Fstop;
	Lens.DepthOfFieldSensorWidth = 36.f;
	Lens.DepthOfFieldFocalDistance = FMath::Max(20.f, float(FVector::Dist(ScriptEye, Cine.Focus)));
}

void AWashPlayer::Tick(float DeltaTime)
{
	Super::Tick(DeltaTime);
	Clock += DeltaTime;
	if (!bScripted)
	{
		ReadInput(DeltaTime);
		Feet += Velocity * DeltaTime;
		KeepOffPigs();
	}
	const float Walk = Velocity.Size2D() / 125.f;
	Stride += Velocity.Size2D() * DeltaTime / 72.f;
	Kick = FMath::FInterpTo(Kick, bSpray ? 1.f : 0.f, DeltaTime, 8.f);

	// A phone held in one hand: it trails the aim a little and drifts, mostly sideways. Its stabiliser takes out nearly all of the wobble.
	const auto Noise = [this](float Rate, float Offset) { return FMath::PerlinNoise1D(Clock * Rate + Offset); };
	FollowAim(DeltaTime);
	FRotator Shake;
	Shake.Pitch = 1.5f * Noise(0.62f, 3.1f) + (0.16f + 0.06f * Kick) * Noise(3.7f, 9.4f) + (0.08f + 0.06f * Kick) * Noise(9.f, 1.7f) + 0.55f * Walk * FMath::Sin(Stride * UE_TWO_PI * 2.f);
	Shake.Yaw = 2.8f * Noise(0.53f, 17.3f) + (0.16f + 0.06f * Kick) * Noise(3.2f, 23.9f) + (0.08f + 0.06f * Kick) * Noise(8.3f, 5.2f) + 0.45f * Walk * FMath::Sin(Stride * UE_TWO_PI);
	Shake.Roll = 1.8f + Lean + 4.2f * Noise(0.41f, 31.7f) + 0.7f * Noise(2.6f, 37.7f) + 0.6f * Walk * FMath::Sin(Stride * UE_TWO_PI + 0.6f);
	// Now and then the grip shifts: long calm stretches, then a small slip.
	Shake.Pitch += 1.1f * FMath::Cube(Noise(1.9f, 101.f));
	Shake.Yaw += 1.4f * FMath::Cube(Noise(1.7f, 107.f));
	if (Cine.bOn)
	{
		View = Facing;
		Shake = FRotator(Shake.Pitch, Shake.Yaw, Shake.Roll - 1.8f) * Cine.Shake;
	}
	const FQuat Look = FQuat(View) * FQuat(Shake);
	FVector Eye = bScripted ? ScriptEye : Feet + FVector(0, 0, EyeHeight);
	Eye += Look.RotateVector(FVector(1.2f * Noise(0.6f, 41.f), 1.8f * Noise(0.5f, 47.f), 1.5f * Noise(0.7f, 53.f)));
	Eye.Z += 1.6f * Walk * FMath::Sin(Stride * UE_TWO_PI * 2.f + 0.8f);
	SetActorLocation(FVector(Eye.X, Eye.Y, 0));
	Camera->SetWorldLocationAndRotation(Eye, Look);

	// The hose is in the other hand, low on the right, and follows the aim more loosely than the eyes.
	HoseAim = FMath::RInterpTo(HoseAim, Aim, DeltaTime, 14.f);
	const FQuat Hand = FQuat(FMath::Lerp(View, HoseAim, 0.35f));
	FVector Grip = Eye + Hand.RotateVector(FVector(62.f + 1.5f * Noise(1.1f, 61.f) - 2.f * Kick, 21.f + 2.f * Noise(0.9f, 67.f) + 13.f * Noise(0.27f, 83.f), -20.5f + 2.f * Noise(1.0f, 71.f) + 5.f * Noise(0.33f, 89.f) + 0.5f * Kick * Noise(17.f, 73.f)));
	const float Range = FMath::Clamp(Eye.Z / FMath::Max(0.12f, FMath::Sin(FMath::DegreesToRadians(-HoseAim.Pitch))), 120.f, 900.f);
	FVector To = Eye + HoseAim.Vector() * Range;
	if (Cine.bOn)
	{
		Grip = Cine.Hose;
		To = Cine.Aim;
	}
	const float Flight = FVector::Dist(To, Grip) / 1700.f;
	To.Z += 490.f * Flight * Flight;
	const FVector Direction = (To - Grip).GetSafeNormal();
	Hose->SetWorldLocationAndRotation(Grip, FRotationMatrix::MakeFromXZ(Direction, FVector::UpVector).ToQuat());
	Water->Simulate(DeltaTime, bSpray, Grip + Direction * 3.4f, Direction, Eye);

	Listen(DeltaTime, Eye);
}

/** The arm with the hose moves first. The phone hand is heavier: it starts late, swings after it and settles softly. */
void AWashPlayer::FollowAim(float DeltaTime)
{
	constexpr float Pull = 7.5f, Damp = 0.88f;
	const int32 Steps = FMath::Clamp(FMath::CeilToInt(DeltaTime * 120.f), 1, 12);
	const float H = DeltaTime / Steps;
	for (int32 i = 0; i < Steps; ++i)
	{
		const FVector2D Gap(FMath::FindDeltaAngleDegrees(View.Yaw, Facing.Yaw), FMath::FindDeltaAngleDegrees(View.Pitch, Facing.Pitch));
		Swing += (Gap * Pull * Pull - Swing * 2.f * Damp * Pull) * H;
		View.Yaw += Swing.X * H;
		View.Pitch += Swing.Y * H;
	}
	// The wrist tips a little into a turn.
	Lean = FMath::FInterpTo(Lean, FMath::Clamp(Swing.X * 0.05f, -2.6f, 2.6f), DeltaTime, 4.f);
}

/** Every loop runs all the time. Only the loudness changes, so nothing starts or stops with a click. */
void AWashPlayer::Listen(float DeltaTime, const FVector& Eye)
{
	const float Hit = Water->HitStrength;
	const auto Ease = [DeltaTime](UAudioComponent* Sound, float Target, float Rate)
	{
		if (Sound->Sound)
		{
			Sound->SetVolumeMultiplier(FMath::FInterpTo(Sound->VolumeMultiplier, FMath::Max(Target, 0.001f), DeltaTime, Rate));
		}
	};
	const float Dirt = FMath::Clamp(Water->HitDirt, 0.f, 1.f);
	// Spraying into the open is a thin hiss. Against something close, the splash covers part of it.
	Ease(SpraySound, bSpray ? 0.62f - 0.14f * Hit : 0.f, bSpray ? 14.f : 9.f);
	SpraySound->SetPitchMultiplier(0.985f + 0.03f * FMath::PerlinNoise1D(Clock * 0.8f) + 0.02f * Kick);
	Ease(SkinSound, Water->bHitPig ? Hit * (1.f - 0.75f * Dirt) : 0.f, 10.f);
	Ease(MudSound, Hit * (Water->bHitPig ? 1.15f : 0.55f) * FMath::Sqrt(Dirt), 10.f);
	Ease(FloorSound, Water->bHitPig ? 0.f : Hit * (0.9f - 0.4f * Dirt), 10.f);
	if (Hit > 0.f)
	{
		for (UAudioComponent* Sound : { SkinSound.Get(), MudSound.Get(), FloorSound.Get() })
		{
			Sound->SetWorldLocation(FMath::VInterpTo(Sound->GetComponentLocation(), Water->HitPoint, DeltaTime, 18.f));
		}
	}
}

AWashGame::AWashGame()
{
	PrimaryActorTick.bCanEverTick = true;
	DefaultPawnClass = AWashPlayer::StaticClass();
}

void AWashGame::StartPlay()
{
	Super::StartPlay();
	if (APlayerController* PC = GetWorld()->GetFirstPlayerController())
	{
		PC->SetInputMode(FInputModeGameOnly());
		PC->SetShowMouseCursor(false);
	}
	// Pigs placed too close shuffle apart before anyone sees them.
	TArray<APig*> Pigs;
	for (TActorIterator<APig> It(GetWorld()); It; ++It)
	{
		Pigs.Add(*It);
	}
	for (int32 Pass = 0; Pass < 80; ++Pass)
	{
		for (APig* A : Pigs)
		{
			for (APig* B : Pigs)
			{
				TArray<FVector2D, TInlineAllocator<3>> Ca, Cb;
				A->GetCircles(Ca);
				B->GetCircles(Cb);
				FVector2D Push = FVector2D::ZeroVector;
				for (const FVector2D& P : Ca)
				{
					for (const FVector2D& Q : Cb)
					{
						const float Gap = (P - Q).Size() - A->GetCircleRadius() - B->GetCircleRadius() - 4.f;
						Push += A != B && Gap < 0.f ? (P - Q).GetSafeNormal() * -Gap * 0.2f : FVector2D::ZeroVector;
					}
				}
				A->AddActorWorldOffset(FVector(Push, 0.f));
			}
			if (A->bWanders)
			{
				FVector P = A->GetActorLocation();
				P.X = FMath::Clamp(P.X, A->Bounds.Min.X, A->Bounds.Max.X);
				P.Y = FMath::Clamp(P.Y, A->Bounds.Min.Y, A->Bounds.Max.Y);
				A->SetActorLocation(P);
			}
		}
	}
	FString File, Text;
	if (!FParse::Value(FCommandLine::Get(), TEXT("WashShots="), File) || !FParse::Value(FCommandLine::Get(), TEXT("WashOut="), Out) || !FFileHelper::LoadFileToString(Text, *File))
	{
		return;
	}
	TArray<TSharedPtr<FJsonValue>> List;
	FJsonSerializer::Deserialize(TJsonReaderFactory<>::Create(Text), List);
	for (const TSharedPtr<FJsonValue>& Item : List)
	{
		const TSharedPtr<FJsonObject> O = Item->AsObject();
		const auto Vec = [&O](const TCHAR* Key, const FVector& Or)
		{
			const TArray<TSharedPtr<FJsonValue>>* A;
			return O->TryGetArrayField(Key, A) ? FVector((*A)[0]->AsNumber(), (*A)[1]->AsNumber(), (*A)[2]->AsNumber()) : Or;
		};
		FShot S;
		S.Name = O->GetStringField(TEXT("name"));
		S.Eye = Vec(TEXT("eye"), FVector::ZeroVector);
		S.EyeEnd = Vec(TEXT("eyeEnd"), S.Eye);
		S.Look = Vec(TEXT("look"), FVector::ZeroVector);
		S.LookEnd = Vec(TEXT("lookEnd"), S.Look);
		S.Aim = Vec(TEXT("aim"), S.Look);
		S.AimEnd = Vec(TEXT("aimEnd"), O->HasField(TEXT("aim")) ? S.Aim : S.LookEnd);
		O->TryGetNumberField(TEXT("wash"), S.Wash);
		O->TryGetNumberField(TEXT("floor"), S.Floor);
		O->TryGetNumberField(TEXT("seconds"), S.Seconds);
		O->TryGetNumberField(TEXT("settle"), S.Settle);
		O->TryGetNumberField(TEXT("frames"), S.Frames);
		O->TryGetBoolField(TEXT("spray"), S.bSpray);
		O->TryGetBoolField(TEXT("hold"), S.bHold);
		O->TryGetBoolField(TEXT("keys"), S.bKeys);
		O->TryGetBoolField(TEXT("every"), S.bEvery);
		O->TryGetBoolField(TEXT("linear"), S.bLinear);
		O->TryGetNumberField(TEXT("step"), S.Step);
		const TArray<TSharedPtr<FJsonValue>>* Spots;
		if (O->TryGetArrayField(TEXT("targets"), Spots))
		{
			for (const TSharedPtr<FJsonValue>& Spot : *Spots)
			{
				const TArray<TSharedPtr<FJsonValue>>& XY = Spot->AsArray();
				S.Targets.Add(FVector(XY[0]->AsNumber(), XY[1]->AsNumber(), 0.0));
			}
		}
		O->TryGetNumberField(TEXT("slow"), S.Slow);
		O->TryGetNumberField(TEXT("strokes"), S.Strokes);
		S.Cine.bOn = O->HasField(TEXT("hose"));
		S.Cine.Hose = Vec(TEXT("hose"), S.Eye);
		S.HoseEnd = Vec(TEXT("hoseEnd"), S.Cine.Hose);
		S.Cine.Focus = Vec(TEXT("focus"), S.Look);
		S.FocusEnd = Vec(TEXT("focusEnd"), O->HasField(TEXT("focus")) ? S.Cine.Focus : S.LookEnd);
		O->TryGetNumberField(TEXT("fov"), S.Cine.Fov);
		O->TryGetNumberField(TEXT("fstop"), S.Cine.Fstop);
		O->TryGetNumberField(TEXT("shake"), S.Cine.Shake);
		Shots.Add(S);
	}
}

void AWashGame::Tick(float DeltaTime)
{
	Super::Tick(DeltaTime);
	if (Shots.Num())
	{
		Film(DeltaTime);
	}
}

/** Each shot runs for its length. Its frames are taken at the end, 1/10 s apart. */
/** Where the jet should land: back and forth along the near side of one pig, from its back down to its belly, then on to the next. */
FVector AWashGame::WashOneByOne(const FShot& S, float Part, const FVector& From)
{
	if (bCut)
	{
		Washing.Reset();
		for (const FVector& Spot : S.Targets)
		{
			APig* Best = nullptr;
			for (TActorIterator<APig> It(GetWorld()); It; ++It)
			{
				if (!Best || FVector::DistSquared2D(It->GetActorLocation(), Spot) < FVector::DistSquared2D(Best->GetActorLocation(), Spot))
				{
					Best = *It;
				}
			}
			Washing.Add(Best);
		}
	}
	const auto Point = [&](int32 i, float V)
	{
		const APig* Pig = Washing[i].Get();
		const FVector Side = Pig->GetActorRightVector() * FMath::Sign(FVector::DotProduct(Pig->GetActorRightVector(), From - Pig->GetActorLocation()));
		const float Along = FMath::Sin(UE_PI * S.Strokes * V) * 41.f;
		const float Up = FMath::Lerp(66.f, 33.f, V) + 2.5f * FMath::Sin(V * 31.f);
		return Pig->GetActorLocation() * FVector(1, 1, 0) + (Pig->GetActorForwardVector() * Along + Side * 14.f) * 1.1f + FVector(0, 0, Up);
	};
	const float Turn = Part * Washing.Num();
	const int32 i = FMath::Min(FMath::FloorToInt32(Turn), Washing.Num() - 1);
	const float V = Turn - i, Move = i > 0 ? 0.1f : 0.f;
	return V < Move ? FMath::Lerp(Point(i - 1, 1.f), Point(i, 0.f), FMath::SmoothStep(0.f, 1.f, V / Move)) : Point(i, (V - Move) / (1.f - Move));
}

void AWashGame::Film(float DeltaTime)
{
	AWashPlayer* Player = Cast<AWashPlayer>(UGameplayStatics::GetPlayerPawn(this, 0));
	if (!Player)
	{
		return;
	}
	if (Shot >= Shots.Num())
	{
		if ((Time += DeltaTime) > 0.5f)
		{
			FPlatformMisc::RequestExit(false);
		}
		return;
	}
	const FShot& S = Shots[Shot];
	APig::bHold = S.bHold;
	Time += DeltaTime;
	if (Time > 0.3f)
	{
		ShotTime += FApp::GetDeltaTime();
		++ShotFrames;
	}
	// The reference shots show a floor that has been hosed for a while. A shot can ask for another one.
	if (bCut && (Shot == 0 || S.Floor > -1.f))
	{
		for (TActorIterator<APen> It(GetWorld()); It; ++It)
		{
			It->SetStartWash(S.Floor > -1.f ? S.Floor : 0.38f);
		}
	}
	if (bCut && S.Wash >= 0.f)
	{
		FRandomStream Mix(4);
		for (TActorIterator<APen> It(GetWorld()); It; ++It)
		{
			It->SetStartWash(FMath::Lerp(0.38f, 1.0f, S.Wash));
		}
		for (TActorIterator<APig> It(GetWorld()); It; ++It)
		{
			It->SetStartWash(FMath::Lerp(It->StartWash, Mix.FRandRange(0.35f, 1.5f), S.Wash));
		}
	}
	const float Total = S.Settle + S.Seconds;
	const float Part = FMath::Clamp((Time - S.Settle) / S.Seconds, 0.f, 1.f);
	const float Alpha = S.bLinear ? Part : FMath::SmoothStep(0.f, 1.f, Part);
	const float Swept = S.Strokes == 1.f ? Alpha : 0.5f - 0.5f * FMath::Cos(UE_PI * S.Strokes * Part);
	if (S.bEvery)
	{
		GetWorldSettings()->SetTimeDilation(S.Slow);
	}
	if (S.bKeys)
	{
		// Hold W and the left mouse button and pull the mouse right, as a player would.
		APlayerController* PC = GetWorld()->GetFirstPlayerController();
		const auto Send = [PC](const FKey& Key, EInputEvent Event, float Amount)
		{
			PC->InputKey(FInputKeyEventArgs::CreateSimulated(Key, Event, Amount, Key.IsAxis1D() ? 1 : -1));
		};
		if (bCut)
		{
			Send(EKeys::W, IE_Pressed, 1.f);
			Send(EKeys::LeftMouseButton, IE_Pressed, 1.f);
			UE_LOG(LogTemp, Display, TEXT("LogWash keys start at %s facing %.1f"), *Player->GetActorLocation().ToCompactString(), Player->Camera->GetComponentRotation().Yaw);
		}
		Send(EKeys::MouseX, IE_Axis, 0.35f);
	}
	else
	{
	FVector Target = FMath::Lerp(S.Aim, S.AimEnd, Swept), LookAt = FMath::Lerp(S.Look, S.LookEnd, Alpha);
	if (S.Targets.Num() > 0)
	{
		// The camera drifts after the jet, but slowly, as an arm would.
		Target = WashOneByOne(S, Part, FMath::Lerp(S.Eye, S.EyeEnd, Alpha));
		Following = bCut ? Target : FMath::VInterpTo(Following, Target, DeltaTime, 0.9f);
		LookAt = FMath::Lerp(LookAt, Following, 0.4f);
	}
	Player->Drive(FMath::Lerp(S.Eye, S.EyeEnd, Alpha), LookAt, Target, S.bSpray && Time > 0.f, bCut);
	AWashPlayer::FCine Cine = S.Cine;
	Cine.Hose = FMath::Lerp(S.Cine.Hose, S.HoseEnd, Alpha);
	Cine.Aim = Target;
	Cine.Focus = FMath::Lerp(S.Cine.Focus, S.FocusEnd, Alpha);
	Player->SetCine(Cine);
	}
	bCut = false;
	if (S.bEvery && Time > S.Settle && Time <= Total)
	{
		if (ShotFrames % S.Step != 0)
		{
			return;
		}
		FScreenshotRequest::RequestScreenshot(FString::Printf(TEXT("%s/%s_%04d.png"), *Out, *S.Name, Taken++), false, false);
		return;
	}
	if (S.bEvery ? Time > Total : Time > Total - (S.Frames - 1 - Taken) * 0.1f)
	{
		if (S.bEvery)
		{
			Taken = S.Frames;
		}
		else
		{
			FScreenshotRequest::RequestScreenshot(FString::Printf(TEXT("%s/%s_%02d.png"), *Out, *S.Name, Taken), false, false);
		}
		if (++Taken >= S.Frames)
		{
			float Clean = 0.f;
			int32 Num = 0;
			for (TActorIterator<APig> It(GetWorld()); It; ++It)
			{
				Clean += It->GetCleanShare();
				++Num;
			}
			if (S.bKeys)
			{
				UE_LOG(LogTemp, Display, TEXT("LogWash keys end at %s facing %.1f water %d"), *Player->GetActorLocation().ToCompactString(), Player->Camera->GetComponentRotation().Yaw, int32(Player->Water->HitStrength > 0.f));
			}
			UE_LOG(LogTemp, Display, TEXT("LogWash %s clean %.3f fps %.0f"), *S.Name, Clean / FMath::Max(1, Num), ShotFrames / FMath::Max(0.001, ShotTime));
			ShotTime = 0.0;
			ShotFrames = 0;
			++Shot;
			Taken = 0;
			Time = 0.f;
			bCut = true;
		}
	}
}
