#pragma once

#include "CoreMinimal.h"
#include "GameFramework/Actor.h"
#include "Pen.generated.h"

class UStaticMeshComponent;
class UWashPaint;

/** The pen's floor. The hose rinses its sludge away and leaves dark wet concrete. */
UCLASS()
class WASHPIGS_API APen : public AActor
{
	GENERATED_BODY()

public:
	APen();

	/** Water landed. Returns how dirty the floor is there. */
	/** How much of the floor starts scoured, 0 to 1. */
	void SetStartWash(float Wash);
	float OnWater(const FHitResult& Hit, const FVector& Velocity, float Amount);

	UPROPERTY(VisibleAnywhere, Category = "Pen")
	TObjectPtr<UStaticMeshComponent> Floor;

	UPROPERTY(VisibleAnywhere, Category = "Pen")
	TObjectPtr<UWashPaint> Paint;

protected:
	virtual void BeginPlay() override;
};
