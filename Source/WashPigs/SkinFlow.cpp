#include "SkinFlow.h"

#include "WashPaint.h"

namespace
{
	struct FSkinPoint
	{
		float X, Y, Z, NX, NY, NZ;
	};
	// Points and normals spread evenly over the rest-pose skin, cm, Unreal axes. Written by tools/art/make_fx.py.
	const FSkinPoint Skin[] = {
#include "PigSkin.inl"
	};
	// The same spots of skin on the other body shapes.
	const FVector3f Others[][UE_ARRAY_COUNT(Skin)] = {
#include "PigShapes.inl"
	};
	static_assert(UE_ARRAY_COUNT(Others) == FSkinFlow::Shapes - 1);
	constexpr float Cell = 6.f;
	float FlowRate = 2.f, FlowSilt = 60.f;
	FAutoConsoleVariableRef CFlowRate(TEXT("wash.Flow"), FlowRate, TEXT("Washing per second by water running off"));
	FAutoConsoleVariableRef CFlowSilt(TEXT("wash.Silt"), FlowSilt, TEXT("Brown the running water leaves behind"));

	FVector Point(int32 Shape, int32 i)
	{
		return Shape ? FVector(Others[Shape - 1][i]) : FVector(Skin[i].X, Skin[i].Y, Skin[i].Z);
	}

	FIntVector CellOf(const FVector& P)
	{
		return FIntVector(FMath::FloorToInt(P.X / Cell), FMath::FloorToInt(P.Y / Cell), FMath::FloorToInt(P.Z / Cell));
	}

	/** Skin points by grid cell, for each shape. */
	const TMultiMap<FIntVector, int32>& Grid(int32 Shape)
	{
		static const TArray<TMultiMap<FIntVector, int32>> Maps = []
		{
			TArray<TMultiMap<FIntVector, int32>> M;
			M.SetNum(FSkinFlow::Shapes);
			for (int32 s = 0; s < FSkinFlow::Shapes; ++s)
			{
				for (int32 i = 0; i < UE_ARRAY_COUNT(Skin); ++i)
				{
					M[s].Add(CellOf(Point(s, i)), i);
				}
			}
			return M;
		}();
		return Maps[Shape];
	}

	int32 Nearest(const FVector& P, int32 Shape)
	{
		float Best = TNumericLimits<float>::Max();
		int32 Index = 0;
		const auto Try = [&](int32 i)
		{
			const float D = FVector::DistSquared(P, Point(Shape, i));
			if (D < Best)
			{
				Best = D;
				Index = i;
			}
		};
		const FIntVector C = CellOf(P);
		TArray<int32, TInlineAllocator<32>> Near;
		bool bFound = false;
		for (int32 x = -1; x <= 1; ++x)
		{
			for (int32 y = -1; y <= 1; ++y)
			{
				for (int32 z = -1; z <= 1; ++z)
				{
					Near.Reset();
					Grid(Shape).MultiFind(C + FIntVector(x, y, z), Near);
					bFound |= Near.Num() > 0;
					for (const int32 i : Near)
					{
						Try(i);
					}
				}
			}
		}
		for (int32 i = 0; !bFound && i < UE_ARRAY_COUNT(Skin); ++i)
		{
			Try(i);
		}
		return Index;
	}
}

FVector FSkinFlow::ToBase(const FVector& P, int32 Shape)
{
	if (Shape <= 0 || Shape >= Shapes)
	{
		return P;
	}
	const int32 i = Nearest(P, Shape);
	return Point(0, i) + (P - Point(Shape, i));
}

FVector FSkinFlow::Snap(const FVector& P, FVector& Normal)
{
	const FSkinPoint& S = Skin[Nearest(P, 0)];
	Normal = FVector(S.NX, S.NY, S.NZ);
	const FVector Q(S.X, S.Y, S.Z);
	// On the plane of the nearest point, but never far from it.
	const FVector Along = FVector::VectorPlaneProject(P - Q, Normal);
	return Q + Along.GetClampedToMaxSize(2.5f);
}

float FSkinFlow::DirtAt(const FVector& P, const UWashPaint& Paint)
{
	float Best = TNumericLimits<float>::Max(), Wash = 1.f;
	for (int32 i = 0; i < Paint.Samples.Num(); ++i)
	{
		const float D = FVector::DistSquared(P, Paint.Samples[i]);
		if (D < Best)
		{
			Best = D;
			Wash = Paint.SampleWash[i];
		}
	}
	return FMath::Clamp(1.1f - Wash, 0.f, 1.f);
}

void FSkinFlow::Land(const FVector& P, const FVector& Direction, float Dirt, float Amount, FRandomStream& Random)
{
	Debt += Amount * 130.f;
	while (Debt > 1.f)
	{
		Debt -= 1.f;
		if (Rivulets.Num() >= 90)
		{
			continue;
		}
		FVector Normal;
		FRivulet R;
		R.P = Snap(P + Random.GetUnitVector() * 3.f, Normal);
		// The jet flattens into a sheet that shoots out along the skin, mostly onwards.
		const FVector Out = FVector::VectorPlaneProject(Direction * 0.7f + Random.GetUnitVector(), Normal).GetSafeNormal();
		R.V = Out * Random.FRandRange(60.f, 260.f);
		R.Water = Random.FRandRange(0.5f, 1.f);
		R.Silt = Dirt;
		R.Radius = FMath::Lerp(0.8f, 4.2f, FMath::Square(Random.FRand()));
		R.Phase = Random.FRandRange(0.f, 100.f);
		Rivulets.Add(R);
	}
}

void FSkinFlow::Step(float DeltaTime, UWashPaint& Paint, FRandomStream& Random, TArray<FDrip>& Drips)
{
	const float Dt = FMath::Min(DeltaTime, 0.05f);
	for (int32 i = Rivulets.Num() - 1; i >= 0; --i)
	{
		FRivulet& R = Rivulets[i];
		const int32 Steps = FMath::Clamp(FMath::CeilToInt(R.V.Size() * Dt / (R.Radius * 1.2f)), 1, 4);
		const float H = Dt / Steps;
		bool bGone = false;
		// It picks up mud on dirty skin and slowly runs clear on clean skin.
		R.Silt = FMath::FInterpTo(R.Silt, FMath::Max(R.Silt * 0.6f, DirtAt(R.P, Paint)), Dt, 3.f);
		for (int32 s = 0; s < Steps && !bGone; ++s)
		{
			FVector Normal;
			R.P = Snap(R.P, Normal);
			const FVector Down = FVector::VectorPlaneProject(FVector(0, 0, -1), Normal);
			// Gravity against the drag of the bristles. Clumps of hair push the water from side to side.
			const FVector Across = FVector::CrossProduct(Normal, Down).GetSafeNormal();
			R.Phase += H * 5.f;
			R.V += (Down * 1300.f + Across * 800.f * FMath::PerlinNoise1D(R.Phase)) * H;
			R.V *= FMath::Exp(-(9.f + 5.f * R.Silt) * H);
			R.V = FVector::VectorPlaneProject(R.V, Normal);
			R.P += R.V * H;
			R.Water -= H * 0.6f;
			FWashBrush B;
			B.Position = R.P;
			B.Radius = R.Radius * (0.7f + 0.5f * R.Water);
			B.Wash = FlowRate * R.Water * H;
			B.Wet = 9.f * H;
			B.Silt = (FlowSilt * R.Silt - 0.6f) * R.Water * H;
			Paint.Paint(B);
			// Water lets go where the skin faces the ground, and at the feet.
			if (R.Water <= 0.f || R.P.Z < 1.5f || (Normal.Z < -0.75f && Random.FRand() < H * 9.f))
			{
				if (R.Water > 0.f && R.P.Z > 4.f)
				{
					Drips.Add({ R.P, R.Silt });
				}
				bGone = true;
			}
		}
		if (bGone)
		{
			Rivulets.RemoveAtSwap(i, EAllowShrinking::No);
		}
	}
}
