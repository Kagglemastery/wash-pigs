#pragma once

#include "CoreMinimal.h"
#include "Components/ActorComponent.h"
#include "WashPaint.generated.h"

class UMaterialInstanceDynamic;
class UMaterialInterface;
class UTextureRenderTarget2D;

/** A round stroke of water in a surface's rest space, cm. */
struct FWashBrush
{
	FVector Position = FVector::ZeroVector;
	float Radius = 1.f;
	float Wash = 0.f;	// mud taken off
	float Wet = 0.f;
	float Silt = 0.f;	// brown water left behind, negative to rinse it away
};

/** Keeps where water has hit a surface. Brushes are spheres in the surface's own rest space, so UV seams never show.
 *  Target channels: R mud washed off, G wetness, B brown water. G and B drain away with time. */
UCLASS()
class WASHPIGS_API UWashPaint : public UActorComponent
{
	GENERATED_BODY()

public:
	UWashPaint();

	void Setup(FIntPoint Size, UMaterialInterface* Brush);
	void Paint(const FWashBrush& Brush);
	/** Share of the sample points that are clean, 0 to 1. */
	float GetCleanShare() const;

	/** Points the clean share is measured at. A point is clean at 1. */
	TArray<FVector> Samples;
	TArray<float> SampleWash;

	/** Share of the brown water left after each tenth of a second. */
	float Drain = 0.945f;

	UPROPERTY(Transient)
	TObjectPtr<UTextureRenderTarget2D> Target;

	virtual void TickComponent(float DeltaTime, ELevelTick TickType, FActorComponentTickFunction* ThisTickFunction) override;

private:
	TArray<FWashBrush> Queue;
	float Drying = 0.f, FadeTimer = 0.f;

	UPROPERTY(Transient)
	TArray<TObjectPtr<UMaterialInstanceDynamic>> Brushes;
	UPROPERTY(Transient)
	TObjectPtr<UMaterialInterface> Fade;
};
