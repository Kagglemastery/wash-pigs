#pragma once

#include "CoreMinimal.h"
#include "Animation/AnimInstance.h"
#include "PigAnim.generated.h"

class UAnimSequence;

enum class EPigClip : uint8 { Idle, Walk, Sniff, Shake, Num };

/** What the pig's body should do this frame. Angles in degrees. */
struct FPigPose
{
	TStaticArray<float, 4> Time{ InPlace, 0.f };
	TStaticArray<float, 4> Weight{ InPlace, 0.f };
	float HeadYaw = 0.f;
	float HeadPitch = 0.f;
	float SpineYaw = 0.f;
	float LeftEar = 0.f;
	float RightEar = 0.f;
	float Tail = 0.f;
	float Hunch = 0.f;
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
