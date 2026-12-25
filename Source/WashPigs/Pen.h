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

	/** How much of the floor starts scoured, 0 to 1. */
	void SetStartWash(float Wash);
	/** Water landed. Returns how dirty the floor is there. */
	float OnWater(const FHitResult& Hit, const FVector& Velocity, float Amount);

	/** Brown water reached the floor. It spreads, creeps downhill in crooked streams and pools in the hollows. */
	void Runoff(const FVector& Place, float Dirt, float Amount);

	virtual void Tick(float DeltaTime) override;

	UPROPERTY(VisibleAnywhere, Category = "Pen")
	TObjectPtr<UStaticMeshComponent> Floor;

	UPROPERTY(VisibleAnywhere, Category = "Pen")
	TObjectPtr<UWashPaint> Paint;

protected:
	virtual void BeginPlay() override;

private:
	/** Below zero, sludge covers the whole slab. */
	float StartWash = -0.35f;
	float WaveDebt = 0.f;
	int32 Waves = 0;

	struct FStream
	{
		FVector2D P, V;
		float Radius, Silt, Left, Phase;
		bool bWave = false;	// sludge rolling ahead of the jet
	};
	TArray<FStream> Streams;
};
