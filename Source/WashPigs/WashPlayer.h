#pragma once

#include "CoreMinimal.h"
#include "GameFramework/GameModeBase.h"
#include "GameFramework/Pawn.h"
#include "WashPlayer.generated.h"

class UAudioComponent;
class UCameraComponent;
class UStaticMeshComponent;
class UWaterSpray;

/** The person with the phone and the hose. */
UCLASS()
class WASHPIGS_API AWashPlayer : public APawn
{
	GENERATED_BODY()

public:
	AWashPlayer();

	/** Scripted control for captures. */
	void Drive(const FVector& Eye, const FVector& LookAt, const FVector& AimAt, bool bSprayNow, bool bCut);

	/** A film camera instead of a phone, for trailers: steady, with a lens, and with the hose held by someone out of the picture. */
	struct FCine
	{
		bool bOn = false;
		FVector Hose = FVector::ZeroVector, Aim = FVector::ZeroVector, Focus = FVector::ZeroVector;
		float Fov = 40.f, Fstop = 2.8f, Shake = 0.25f;
	};
	void SetCine(const FCine& Settings);

	/** Phone height above the floor, cm. */
	UPROPERTY(EditAnywhere, Category = "Player")
	float EyeHeight = 178.f;

	/** Where the player may stand, cm. */
	UPROPERTY(EditAnywhere, Category = "Player")
	FBox2D Bounds = FBox2D(FVector2D(35, -865), FVector2D(565, -30));

	UPROPERTY(VisibleAnywhere, Category = "Player")
	TObjectPtr<UCameraComponent> Camera;

	UPROPERTY(VisibleAnywhere, Category = "Player")
	TObjectPtr<UStaticMeshComponent> Hose;

	UPROPERTY(VisibleAnywhere, Category = "Player")
	TObjectPtr<UWaterSpray> Water;

	UPROPERTY(VisibleAnywhere, Category = "Player")
	TObjectPtr<UAudioComponent> SpraySound;

	/** The jet landing on clean wet skin, on caked mud and on concrete. They follow the point of impact and blend. */
	UPROPERTY(VisibleAnywhere, Category = "Player")
	TObjectPtr<UAudioComponent> SkinSound;

	UPROPERTY(VisibleAnywhere, Category = "Player")
	TObjectPtr<UAudioComponent> MudSound;

	UPROPERTY(VisibleAnywhere, Category = "Player")
	TObjectPtr<UAudioComponent> FloorSound;

	UPROPERTY(VisibleAnywhere, Category = "Player")
	TObjectPtr<UAudioComponent> BarnSound;

	virtual void Tick(float DeltaTime) override;

protected:
	virtual void BeginPlay() override;

private:
	void ReadInput(float DeltaTime);
	void KeepOffPigs();
	void FollowAim(float DeltaTime);
	void Listen(float DeltaTime, const FVector& Eye);

	FVector Feet = FVector::ZeroVector;
	FVector Velocity = FVector::ZeroVector;
	FRotator Aim = FRotator::ZeroRotator;
	FRotator Facing = FRotator::ZeroRotator;	// where the phone should point
	FRotator View = FRotator::ZeroRotator;
	FRotator HoseAim = FRotator::ZeroRotator;
	FVector ScriptEye = FVector::ZeroVector;
	FVector2D Swing = FVector2D::ZeroVector;	// how fast the phone is turning, degrees a second: yaw, pitch
	float Lean = 0.f;
	float Stride = 0.f;
	float Kick = 0.f;
	float Clock = 0.f;
	bool bSpray = false;
	bool bScripted = false;
	FCine Cine;
};

/** Starts the game, and films it when run with -WashShots=<json> -WashOut=<folder>. */
UCLASS()
class WASHPIGS_API AWashGame : public AGameModeBase
{
	GENERATED_BODY()

public:
	AWashGame();
	virtual void StartPlay() override;
	virtual void Tick(float DeltaTime) override;

private:
	struct FShot
	{
		FString Name;
		FVector Eye, EyeEnd, Look, LookEnd, Aim, AimEnd;
		float Seconds = 2.f, Settle = 0.f;
		float Wash = -1.f;	// 0 to 1: how far into the wash the herd is, -1 leaves it alone
		float Floor = -9.f;	// how clean the floor starts, -9 leaves it alone
		int32 Frames = 1;
		bool bSpray = true;
		bool bKeys = false;	// play with simulated keys and mouse instead of driving the camera
		bool bHold = false;	// pigs stay where they are
		bool bEvery = false;	// save every frame, for video
		bool bLinear = false;	// glide at an even speed instead of easing in and out
		float Slow = 1.f;		// speed of time
		float Strokes = 1.f;	// how often the jet travels from aim to aimEnd or back
		AWashPlayer::FCine Cine;
		FVector HoseEnd, FocusEnd;
		TArray<FVector> Targets;	// wash the pigs nearest these spots one after the other, instead of aim to aimEnd
		int32 Step = 1;			// with bEvery: save one frame in this many
	};
	void Film(float DeltaTime);
	FVector WashOneByOne(const FShot& S, float Part, const FVector& From);

	TArray<FShot> Shots;
	FString Out;
	int32 Shot = 0;
	int32 Taken = 0;
	float Time = -4.f;
	bool bCut = true;
	double ShotTime = 0.0;
	int32 ShotFrames = 0;
	TArray<TWeakObjectPtr<class APig>> Washing;
	FVector Following = FVector::ZeroVector;
};
