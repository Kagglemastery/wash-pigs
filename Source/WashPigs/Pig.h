#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "PigAnim.h"
#include "Pig.generated.h"

class UAudioComponent;
class USkeletalMeshComponent;
class UWashPaint;

/** A pig in the pen: wanders, sniffs, reacts to water and gets clean. */
UCLASS()
class WASHPIGS_API APig : public AActor
{
	GENERATED_BODY()

public:
	APig();

	/** Water landed on the pig. Amount is the share of the full jet this frame, times seconds. */
	void OnWater(const FHitResult& Hit, const FVector& Direction, float Amount);
	/** Body circles for keeping distance. */
	void GetCircles(TArray<FVector2D, TInlineAllocator<3>>& Out) const;
	float GetCircleRadius() const { return 19.f * Size; }
	/** How dirty the spot is, for tinting the splash. */
	float GetDirtAt(const FHitResult& Hit) const;
	float GetCleanShare() const;
	void SetStartWash(float Wash);

	/** 1 is the modelled size, about 1.4 m long. Market pigs are 1.05 to 1.22. */
	UPROPERTY(EditAnywhere, Category = "Pig")
	float Size = 1.13f;

	/** How clean the pig starts: 0 caked, 1 clean. */
	UPROPERTY(EditAnywhere, Category = "Pig")
	float StartWash = 0.f;

	/** How patchy the starting mud is. */
	UPROPERTY(EditAnywhere, Category = "Pig")
	float Patchiness = 0.3f;

	/** Yellow or pink cast of the skin, -1 to 1. */
	UPROPERTY(EditAnywhere, Category = "Pig")
	float Tint = 0.f;

	/** Area the pig may wander in, cm. */
	UPROPERTY(EditAnywhere, Category = "Pig")
	FBox2D Bounds = FBox2D(FVector2D(35, -870), FVector2D(565, -30));

	/** Keeps every pig where it stands, for repeatable captures. */
	static bool bHold;

	/** Off for pigs in the pens behind, which only stand and look around. */
	UPROPERTY(EditAnywhere, Category = "Pig")
	bool bWanders = true;

	UPROPERTY(VisibleAnywhere, Category = "Pig")
	TObjectPtr<USkeletalMeshComponent> Mesh;

	UPROPERTY(VisibleAnywhere, Category = "Pig")
	TObjectPtr<UWashPaint> Paint;

protected:
	virtual void BeginPlay() override;
	virtual void Tick(float DeltaTime) override;

private:
	void Enter(EPigClip Next, float Seconds);
	void PickNext();
	bool Move(float DeltaTime);
	FVector ToRest(FName Bone, const FVector& World) const;

	EPigClip State = EPigClip::Idle;
	FPigPose Pose;
	FRandomStream Random;
	FVector2D Goal = FVector2D::ZeroVector;
	float StateLeft = 0.f;
	float Speed = 0.f;
	float TurnRate = 0.f;
	float Blocked = 0.f;
	float Soaked = 0.f;
	float SinceWater = 100.f;
	float Annoyance = 0.f;
	float LookYaw = 0.f, LookPitch = 0.f, LookLeft = 0.f;
	float WaterYaw = 0.f;
	float EarTimer = 1.f, EarPulse = 0.f;
	bool bLeftEar = false;
	float GruntTimer = 5.f;
};
