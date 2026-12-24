#pragma once

#include "CoreMinimal.h"
#include "Components/ActorComponent.h"
#include "WashPaint.generated.h"

class UMaterialInstanceDynamic;
class UMaterialInterface;
class UTextureRenderTarget2D;

/** Keeps where water has hit a surface. Brushes are spheres in the surface's own rest space, so UV seams never show.
 *  Target channels: R mud washed off, G wetness, B brown runoff. */
UCLASS()
class WASHPIGS_API UWashPaint : public UActorComponent
{
	GENERATED_BODY()

public:
	UWashPaint();

	void Setup(FIntPoint Size, UMaterialInterface* Brush);
	/** Adds a brush for this frame. Position and radius in rest-space cm, strength in wash per hit. */
	void Paint(const FVector& Position, float Radius, float Strength);
	/** Share of the sample points that are clean, 0 to 1. */
	float GetCleanShare() const;

	/** Points the clean share is measured at, with the wash each needs to be clean. */
	TArray<FVector> Samples;
	TArray<float> SampleWash;

	UPROPERTY(Transient)
	TObjectPtr<UTextureRenderTarget2D> Target;

	virtual void TickComponent(float DeltaTime, ELevelTick TickType, FActorComponentTickFunction* ThisTickFunction) override;

private:
	struct FBrush
	{
		FVector Position;
		float Radius;
		float Strength;
	};
	TArray<FBrush> Queue;

	UPROPERTY(Transient)
	TArray<TObjectPtr<UMaterialInstanceDynamic>> Brushes;
};
