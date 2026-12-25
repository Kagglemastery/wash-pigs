#pragma once

#include "CoreMinimal.h"
#include "ProceduralMeshComponent.h"
#include "WaterSpray.generated.h"

/** Hose water. Parcels of water fly, slow down, break up, collide, splash and drift as mist.
 *  Each is drawn as one camera-facing sprite stretched by its motion during the exposure. */
UCLASS()
class WASHPIGS_API UWaterSpray : public UProceduralMeshComponent
{
	GENERATED_BODY()

public:
	UWaterSpray(const FObjectInitializer& Initializer);

	/** Moves the water one frame. The nozzle's last pose is kept, so a fast sweep bends the jet instead of breaking it. */
	void Simulate(float DeltaTime, bool bOn, const FVector& Nozzle, const FVector& Direction, const FVector& Eye);
	/** A wet pig shaking itself. */
	void Shed(const FVector& Center, const FVector& Extent, float Amount);
	/** A drop of runoff letting go of the skin. */
	void Drip(const FVector& Position, float Dirt);
	/** Where the jet lands this frame, for sound. Zero strength when it does not. */
	FVector HitPoint = FVector::ZeroVector;
	float HitStrength = 0.f;
	FVector HitNormal = FVector::UpVector;
	bool bHitPig = false;
	/** How muddy the spot under the jet is, 0 to 1, smoothed. */
	float HitDirt = 0.f;

protected:
	virtual void BeginPlay() override;

private:
	enum EKind : uint8 { Jet, Mist, Burst, Drops };

	struct FParcel
	{
		FVector Position;
		FVector Velocity;
		float Age;
		float Life;
		float Size;		// half width, cm
		float Growth;	// cm per second
		float Opacity;
		float Drag;
		float Spin;
		float Dirt;
		EKind Kind;
		uint8 Cell;
	};

	void Emit(float DeltaTime, const FVector& Nozzle, const FVector& Direction);
	void Splash(const FHitResult& Hit, const FVector& Velocity, float Dirt, float Scale);
	/** Lumps of caked mud knocked off the coat. */
	void Chip(const FHitResult& Hit, const FVector& Velocity, float Dirt);
	void Add(const FParcel& P);
	void DrawJet(const FVector& Eye);
	void DrawHit(const FVector& Eye, float DeltaTime);
	FVector HitWay = FVector::ForwardVector;
	float HitShow = 0.f;
	void Draw(const FVector& Eye);

	TArray<FParcel> Parcels;
	TWeakObjectPtr<class APen> Floor;
	FRandomStream Random;
	FVector LastNozzle = FVector::ZeroVector;
	FVector LastDirection = FVector::ForwardVector;
	bool bWasOn = false;
	float Debt = 0.f;
	int32 Drawn = 0;

	TArray<FVector> V, N;
	TArray<FVector2D> UV;
	TArray<FColor> C;
	TArray<FProcMeshTangent> T;
};
