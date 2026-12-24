#include "WashPlayer.h"

#include "Camera/CameraComponent.h"
#include "Components/AudioComponent.h"
#include "Components/SkeletalMeshComponent.h"
#include "Components/StaticMeshComponent.h"
#include "Dom/JsonObject.h"
#include "Engine/StaticMesh.h"
#include "EngineUtils.h"
#include "GameFramework/PlayerController.h"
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
}

void AWashPlayer::BeginPlay()
{
	Super::BeginPlay();
	Hose->SetStaticMesh(LoadObject<UStaticMesh>(nullptr, TEXT("/Game/Pen/SM_HoseNozzle")));
	SpraySound->SetSound(LoadObject<USoundBase>(nullptr, TEXT("/Game/Audio/S_Spray"), nullptr, LOAD_NoWarn | LOAD_Quiet));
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
	const float Settle = 1.f - FMath::Exp(-0.55f * DeltaTime);
	Facing.Yaw += YawGap - FMath::Clamp(YawGap, -15.f, 15.f) + FMath::Clamp(YawGap, -15.f, 15.f) * Settle;
	Facing.Pitch += PitchGap - FMath::Clamp(PitchGap, -9.f, 9.f) + FMath::Clamp(PitchGap, -9.f, 9.f) * Settle;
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
		HoseAim = Aim;
	}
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

	// A phone held in one hand: it trails the aim a little, drifts, trembles, and shakes with the hose's push.
	const auto Noise = [this](float Rate, float Offset) { return FMath::PerlinNoise1D(Clock * Rate + Offset); };
	View = FMath::RInterpTo(View, Facing, DeltaTime, 9.f);
	FRotator Shake;
	Shake.Pitch = 1.9f * Noise(0.62f, 3.1f) + (0.45f + 0.35f * Kick) * Noise(3.7f, 9.4f) + (0.10f + 0.12f * Kick) * Noise(9.f, 1.7f) + 0.55f * Walk * FMath::Sin(Stride * UE_TWO_PI * 2.f);
	Shake.Yaw = 2.1f * Noise(0.53f, 17.3f) + (0.42f + 0.35f * Kick) * Noise(3.2f, 23.9f) + (0.10f + 0.12f * Kick) * Noise(8.3f, 5.2f) + 0.45f * Walk * FMath::Sin(Stride * UE_TWO_PI);
	Shake.Roll = 2.4f + 5.5f * Noise(0.41f, 31.7f) + 0.6f * Noise(2.6f, 37.7f) + 0.6f * Walk * FMath::Sin(Stride * UE_TWO_PI + 0.6f);
	const FQuat Look = FQuat(View) * FQuat(Shake);
	FVector Eye = bScripted ? ScriptEye : Feet + FVector(0, 0, EyeHeight);
	Eye += Look.RotateVector(FVector(1.2f * Noise(0.6f, 41.f), 1.8f * Noise(0.5f, 47.f), 1.5f * Noise(0.7f, 53.f)));
	Eye.Z += 1.6f * Walk * FMath::Sin(Stride * UE_TWO_PI * 2.f + 0.8f);
	SetActorLocation(FVector(Eye.X, Eye.Y, 0));
	Camera->SetWorldLocationAndRotation(Eye, Look);

	// The hose is in the other hand, low on the right, and follows the aim more loosely than the eyes.
	HoseAim = FMath::RInterpTo(HoseAim, Aim, DeltaTime, 8.5f);
	const FQuat Hand = FQuat(FMath::Lerp(View, HoseAim, 0.35f));
	const FVector Grip = Eye + Hand.RotateVector(FVector(62.f + 1.5f * Noise(1.1f, 61.f) - 2.f * Kick, 21.f + 2.f * Noise(0.9f, 67.f), -21.5f + 2.f * Noise(1.0f, 71.f) + 0.5f * Kick * Noise(17.f, 73.f)));
	const float Range = FMath::Clamp(Eye.Z / FMath::Max(0.12f, FMath::Sin(FMath::DegreesToRadians(-HoseAim.Pitch))), 120.f, 900.f);
	FVector To = Eye + HoseAim.Vector() * Range;
	const float Flight = FVector::Dist(To, Grip) / 1700.f;
	To.Z += 490.f * Flight * Flight;
	const FVector Direction = (To - Grip).GetSafeNormal();
	Hose->SetWorldLocationAndRotation(Grip, FRotationMatrix::MakeFromXZ(Direction, FVector::UpVector).ToQuat());
	Water->Simulate(DeltaTime, bSpray, Grip + Direction * 3.4f, Direction, Eye);

	if (SpraySound->Sound)
	{
		if (bSpray && !SpraySound->IsPlaying())
		{
			SpraySound->FadeIn(0.08f);
		}
		else if (!bSpray && SpraySound->IsPlaying())
		{
			SpraySound->FadeOut(0.18f, 0.f);
		}
		// Hitting something close is louder and brighter than spraying into the air.
		const float Close = Water->HitStrength / (1.f + FVector::Dist(Eye, Water->HitPoint) / 350.f);
		SpraySound->SetVolumeMultiplier(0.55f + 0.7f * Close);
		SpraySound->SetPitchMultiplier(0.94f + 0.10f * Close + (Water->bHitPig ? -0.05f : 0.f));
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
		O->TryGetNumberField(TEXT("seconds"), S.Seconds);
		O->TryGetNumberField(TEXT("settle"), S.Settle);
		O->TryGetNumberField(TEXT("frames"), S.Frames);
		O->TryGetBoolField(TEXT("spray"), S.bSpray);
		O->TryGetBoolField(TEXT("hold"), S.bHold);
		O->TryGetBoolField(TEXT("keys"), S.bKeys);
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
	if (bCut && S.Wash >= 0.f)
	{
		FRandomStream Mix(4);
		for (TActorIterator<APen> It(GetWorld()); It; ++It)
		{
			It->SetStartWash(FMath::Lerp(0.38f, 0.75f, S.Wash));
		}
		for (TActorIterator<APig> It(GetWorld()); It; ++It)
		{
			It->SetStartWash(FMath::Lerp(It->StartWash, Mix.FRandRange(0.35f, 1.5f), S.Wash));
		}
	}
	const float Total = S.Settle + S.Seconds;
	const float Alpha = FMath::SmoothStep(0.f, 1.f, FMath::Clamp((Time - S.Settle) / S.Seconds, 0.f, 1.f));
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
	Player->Drive(FMath::Lerp(S.Eye, S.EyeEnd, Alpha), FMath::Lerp(S.Look, S.LookEnd, Alpha), FMath::Lerp(S.Aim, S.AimEnd, Alpha), S.bSpray && Time > 0.f, bCut);
	}
	bCut = false;
	if (Time > Total - (S.Frames - 1 - Taken) * 0.1f)
	{
		FScreenshotRequest::RequestScreenshot(FString::Printf(TEXT("%s/%s_%02d.png"), *Out, *S.Name, Taken), false, false);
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
