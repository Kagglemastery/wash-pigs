#pragma once

#include "CoreMinimal.h"

class UWashPaint;

/** Water running over a pig's skin. Rivulets start where the jet lands, are thrown outwards along the skin, slow down in the
 *  bristles, turn downhill, take mud with them and drip off the belly, chin and legs. All in the pig's rest space, cm. */
class FSkinFlow
{
public:
	struct FDrip
	{
		FVector Position;	// rest space
		float Silt;
	};

	/** The closest point of the skin and its normal. */
	static FVector Snap(const FVector& P, FVector& Normal);
	/** Water lands. Direction is the jet's, Dirt how muddy the spot is, Amount the share of the jet times seconds. */
	void Land(const FVector& P, const FVector& Direction, float Dirt, float Amount, FRandomStream& Random);
	/** Moves the rivulets, paints their trails and returns the drops that fell off. */
	/** How muddy the skin is at a point, 0 to 1. */
	static float DirtAt(const FVector& P, const UWashPaint& Paint);
	void Step(float DeltaTime, UWashPaint& Paint, FRandomStream& Random, TArray<FDrip>& Drips);

private:
	struct FRivulet
	{
		FVector P, V;
		float Water;	// 1 when new
		float Silt;		// how brown
		float Radius;
		float Phase;
	};
	TArray<FRivulet> Rivulets;
	float Debt = 0.f;
};
