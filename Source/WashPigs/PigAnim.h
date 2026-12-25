#pragma once

#include "CoreMinimal.h"
#include "Animation/AnimInstance.h"
#include "PigAnim.generated.h"

class UAnimSequence;

enum class EPigClip : uint8 { Idle, Walk, Sniff, Num };

/** A mass on a damped spring, driven by forces. */
struct FPigSpring
{
	float X = 0.f, V = 0.f;

	/** Stiffness as cycles per second, Damping 1 stops without overshoot. */
	float Step(float Target, float Hertz, float Damping, float DeltaTime)
	{
		const float W = 2.f * UE_PI * Hertz;
		const int32 Steps = FMath::Clamp(FMath::CeilToInt(DeltaTime * W * 2.f), 1, 8);
		const float H = DeltaTime / Steps;
		for (int32 i = 0; i < Steps; ++i)
		{
			V += ((Target - X) * W * W - 2.f * Damping * W * V) * H;
			X += V * H;
		}
		return X;
	}
};

/** What the pig's body should do this frame. Angles in degrees. */
struct FPigPose
{
	TStaticArray<float, int32(EPigClip::Num)> Time{ InPlace, 0.f };
	TStaticArray<float, int32(EPigClip::Num)> Weight{ InPlace, 0.f };
	float HeadYaw = 0.f;
	float HeadPitch = 0.f;
	float HeadRoll = 0.f;	// shaking off water
	float SpineYaw = 0.f;
	float LeftEar = 0.f;
	float RightEar = 0.f;
	float Tail = 0.f;
	float Roll = 0.f;		// body leaning over its feet
	float BellySway = 0.f;	// spine twisting behind the shoulders
	float LeftEarSide = 0.f, RightEarSide = 0.f;
	float TailLift = 0.f;
};

/** Blends the pig's clips and layers head, spine, ear and tail turns on top. */
UCLASS(Transient)
class WASHPIGS_API UPigAnim : public UAnimInstance
{
	GENERATED_BODY()

public:
	FPigPose Pose;

	UPROPERTY(Transient)
	TArray<TObjectPtr<UAnimSequence>> Clips;

protected:
	virtual FAnimInstanceProxy* CreateAnimInstanceProxy() override;
};
