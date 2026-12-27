#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "PigAnim.h"
#include "SkinFlow.h"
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
	float GetCircleRadius() const { return 22.f * Size; }
	/** How dirty the spot is, for tinting the splash. */
	float GetDirtAt(const FHitResult& Hit) const;
	/** Mud within a hand's width, 0 to 1. The jet cleans the spot it hits at once, so its spray is colored by what lies around. */
	float GetDirtAround(const FHitResult& Hit) const;
	float GetCleanShare() const;
	void SetStartWash(float Wash);

	/** 1 is the modelled size, about 1.4 m long. Market pigs are 1.05 to 1.22. */
	UPROPERTY(EditAnywhere, Category = "Pig")
	float Size = 1.13f;

	/** Body shape: 0 average, 1 longer and leaner, 2 heavier. */
	UPROPERTY(EditAnywhere, Category = "Pig", meta = (ClampMin = 0, ClampMax = 2))
	int32 Shape = 0;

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
	/** Water has just reached the head or neck. Decides whether the pig moves its head, and how. */
	void ReactToWater(const FVector& Source, bool bNeck);
	void ShakeHead(float DeltaTime);
	FVector ToRest(FName Bone, const FVector& World, bool bVector = false) const;

	/** Once the pig is nearly clean, the last leftovers rinse away by themselves. */
	void Finish(float DeltaTime);
	void Grunt(float Volume, float Pitch);
	/** Washing that takes off even the toughest mud. */
	float GetToughest() const;

	float Soak = 0.f;	// seconds of full jet on this pig so far
	float Rinsed = 0.f;
	int32 RinseNext = 0;

	FSkinFlow Flow;

	EPigClip State = EPigClip::Idle;
	FPigPose Pose;
	FRandomStream Random;
	FVector2D Goal = FVector2D::ZeroVector;
	float StateLeft = 0.f;
	float Speed = 0.f;
	float TurnRate = 0.f;
	float Blocked = 0.f;
	float SinceWater = 100.f;
	float SinceHead = 100.f;	// seconds since water last touched the head or neck
	float HeadSoak = 0.f;		// seconds of full jet on the head in this wash
	float LookYaw = 0.f, LookPitch = 0.f, LookLeft = 0.f;
	float ReactYaw = 0.f, ReactPitch = 0.f, ReactWait = 0.f, ReactHold = 0.f, ReactRest = 0.f;
	float ShakeTime = 0.f, ShakeLength = 0.f, ShakeSize = 0.f, ShakeRest = 0.f;
	float TailTime = 0.f, TailLength = 0.f, TailRest = 5.f;

	/** Pushes the pig off its spot, cm/s. Heavy bodies give way slowly. */
	void Shove(const FVector2D& Impulse) { Push += Impulse; }
	void Contact(float DeltaTime);

	// The body as masses on springs. Muscles set where they pull to; water, steps, turns and other pigs push them around.
	FPigSpring HeadYawS, HeadPitchS, SpineS, RollS, SwayS, EarL, EarR, EarSideL, EarSideR, TailS, TailLiftS, FleshX, FleshZ;
	FVector2D Push = FVector2D::ZeroVector;
	FVector2D LastVelocity = FVector2D::ZeroVector;
	FVector LastPlace = FVector::ZeroVector;
	FVector DentAt = FVector::ZeroVector;
	float Dent = 0.f;
	float EarTimer = 1.f;
	float BlinkIn = 2.f, BlinkTime = 10.f, Shut = 0.f;
	float GruntTimer = 5.f;
};
