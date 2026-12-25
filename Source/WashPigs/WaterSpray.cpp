#include "WaterSpray.h"

#include "Engine/World.h"
#include "EngineUtils.h"
#include "Materials/MaterialInterface.h"
#include "Pen.h"
#include "Pig.h"

namespace
{
	constexpr int32 MaxParcels = 8500;
	constexpr float JetSpeed = 1850.f;		// cm/s
	constexpr float JetRate = 1500.f;		// parcels per second
	constexpr float Shutter = 1.f / 75.f;	// seconds of motion each sprite shows
}

UWaterSpray::UWaterSpray(const FObjectInitializer& Initializer)
	: Super(Initializer)
{
	SetUsingAbsoluteLocation(true);
	SetUsingAbsoluteRotation(true);
	SetUsingAbsoluteScale(true);
	SetCollisionEnabled(ECollisionEnabled::NoCollision);
	CastShadow = false;
	bUseAsyncCooking = true;
	bAffectDistanceFieldLighting = false;
	bVisibleInRayTracing = false;
}

void UWaterSpray::BeginPlay()
{
	Super::BeginPlay();
	Random.Initialize(11);
	const int32 Num = MaxParcels * 4;
	V.Init(FVector::ZeroVector, Num);
	N.Init(FVector::UpVector, Num);
	UV.Init(FVector2D::ZeroVector, Num);
	C.Init(FColor(0, 0, 0, 0), Num);
	T.Init(FProcMeshTangent(1, 0, 0), Num);
	TArray<int32> Index;
	Index.Reserve(MaxParcels * 6);
	for (int32 i = 0; i < MaxParcels; ++i)
	{
		for (const int32 k : { 0, 1, 2, 0, 2, 3 })
		{
			Index.Add(i * 4 + k);
		}
	}
	CreateMeshSection(0, V, Index, N, UV, C, T, false);
	SetMaterial(0, LoadObject<UMaterialInterface>(nullptr, TEXT("/Game/Materials/M_Spray")));
	SetBoundsScale(1.f);
}

void UWaterSpray::Add(const FParcel& P)
{
	if (Parcels.Num() < MaxParcels)
	{
		Parcels.Add(P);
	}
}

void UWaterSpray::Emit(float DeltaTime, const FVector& Nozzle, const FVector& Direction)
{
	Debt += JetRate * DeltaTime;
	const int32 Num = FMath::FloorToInt(Debt);
	Debt -= Num;
	for (int32 i = 0; i < Num; ++i)
	{
		const float Back = (i + Random.FRand()) / Num;	// 0 is now, 1 is the last frame
		const float When = GetWorld()->GetTimeSeconds() - Back * DeltaTime;
		// Turbulence in the nozzle makes the jet wander, so its edge is ragged further out.
		const FVector Wander(FMath::PerlinNoise1D(When * 31.f), FMath::PerlinNoise1D(When * 27.f + 40.f), FMath::PerlinNoise1D(When * 35.f + 80.f));
		// The jet is a bundle of ropes. Each one strays on its own and carries its own lumps and gaps.
		const float Rope = Random.RandRange(0, 5) * 17.3f;
		const FVector Stray(FMath::PerlinNoise1D(When * 13.f + Rope), FMath::PerlinNoise1D(When * 16.f + Rope + 5.f), FMath::PerlinNoise1D(When * 19.f + Rope + 9.f));
		const FVector D = (FMath::Lerp(Direction, LastDirection, Back).GetSafeNormal() + Wander * 0.022f + Stray * 0.042f).GetSafeNormal();
		const float Pulse = 1.f + 0.05f * FMath::PerlinNoise1D((GetWorld()->GetTimeSeconds() - Back * DeltaTime) * 14.f);
		FParcel P;
		P.Velocity = D * JetSpeed * Pulse * Random.FRandRange(0.95f, 1.03f) + Random.GetUnitVector() * (15.f + 190.f * FMath::Cube(Random.FRand()));
		P.Position = FMath::Lerp(Nozzle, LastNozzle, Back) + P.Velocity * Back * DeltaTime;
		P.Age = Back * DeltaTime;
		P.Life = 1.6f;
		P.Size = Random.FRandRange(0.8f, 2.2f);
		P.Growth = 5.f + 27.f * FMath::Square(Random.FRand());
		// The pump delivers the water in uneven lumps, which show as the jet breaks up.
		P.Opacity = 0.40f * (0.25f + 2.5f * FMath::Square(Random.FRand()));
		const float Lump = FMath::Clamp(0.72f + 2.6f * FMath::PerlinNoise1D(When * 34.f + Rope) + 2.2f * FMath::PerlinNoise1D(When * 97.f + Rope), 0.06f, 2.4f);
		P.Drag = Random.FRandRange(0.25f, 0.6f);
		P.Spin = Lump;	// sprites of the jet do not spin, so this holds how much water the lump has
		P.Dirt = 0.f;
		P.Kind = Jet;
		P.Cell = Random.RandRange(0, 3);
		if (Random.FRand() < 0.20f)
		{
			// Loose drops torn off the jet.
			P.Kind = Drops;
			P.Velocity += Random.GetUnitVector() * Random.FRandRange(20.f, 190.f);
			P.Size = 0.8f + 4.2f * FMath::Square(Random.FRand());
			P.Growth = 4.f;
			P.Opacity = 0.70f;
			P.Drag = 0.9f;
		}
		Add(P);
	}
}

void UWaterSpray::Splash(const FHitResult& Hit, const FVector& Velocity, float Dirt, float Scale)
{
	const FVector Normal = Hit.ImpactNormal, In = Velocity.GetSafeNormal();
	const FVector Slide = FVector::VectorPlaneProject(In, Normal);
	const FVector Bounce = (Slide * 0.75f + Normal * 0.55f).GetSafeNormal();
	const float Speed = Velocity.Size();
	// Neighbouring drops leave together, in a handful of strands that change many times a second.
	FRandomStream Strand(FMath::FloorToInt(GetWorld()->GetTimeSeconds() * 24.f) * 7 + Random.RandRange(0, 6));
	// The water leaves lopsided: more to one side, and the side drifts as the jet moves over the skin.
	const float Drift = GetWorld()->GetTimeSeconds() * 1.7f;
	const FVector Side = FVector::VectorPlaneProject(FVector(FMath::PerlinNoise1D(Drift), FMath::PerlinNoise1D(Drift + 31.f), FMath::PerlinNoise1D(Drift + 77.f)) * 2.f, Normal);
	const FVector Ray = (Bounce * 0.8f + FVector::VectorPlaneProject(Strand.GetUnitVector(), Normal).GetSafeNormal() * Strand.FRandRange(0.05f, 0.8f) + Side * 0.55f + Normal * Strand.FRandRange(0.f, 0.5f)).GetSafeNormal();
	const float Throw = Strand.FRandRange(0.4f, 1.3f);
	for (int32 i = 0; i < 4; ++i)
	{
		FParcel P;
		P.Position = Hit.ImpactPoint + Normal * 1.5f;
		P.Velocity = (Ray + Random.GetUnitVector() * 0.22f).GetSafeNormal() * Speed * Throw * (0.06f + 0.36f * FMath::Square(Random.FRand())) * Scale;
		P.Age = 0.f;
		P.Life = Random.FRandRange(0.25f, 0.8f);
		const float Big = FMath::Pow(Random.FRand(), 5.f);
		P.Size = 0.55f + 4.6f * Big;
		P.Growth = Random.FRandRange(1.f, 9.f);
		P.Opacity = (0.06f + 0.80f * FMath::Cube(Random.FRand())) * (1.f - 0.4f * Big);
		if (i == 0 && Random.FRand() < 0.6f)
		{
			// Fine drops are flung well clear of the impact and fill the air in front of the lens.
			P.Velocity = (Ray + Random.GetUnitVector() * 0.8f + FVector(0, 0, 0.35f)).GetSafeNormal() * Speed * Random.FRandRange(0.12f, 0.42f) * Scale;
			P.Life = Random.FRandRange(0.5f, 1.1f);
			P.Size = Random.FRandRange(0.4f, 1.1f);
			P.Growth = 1.f;
			P.Opacity = Random.FRandRange(0.35f, 0.9f);
		}
		P.Drag = 1.5f;
		P.Spin = 0.f;
		P.Dirt = Dirt * Random.FRandRange(0.4f, 1.f);
		P.Kind = Drops;
		P.Cell = Random.RandRange(0, 3);
		Add(P);
	}
	if (Random.FRand() < 0.24f)
	{
		// The crown: a fan of streaks rooted at the impact. It shoots out and tears apart within a few frames.
		FParcel P;
		P.Position = Hit.ImpactPoint + Normal * 1.f;
		P.Velocity = Ray * Speed * Random.FRandRange(0.10f, 0.38f);
		P.Age = 0.f;
		P.Life = Random.FRandRange(0.06f, 0.17f);
		P.Size = Random.FRandRange(5.f, 13.f);
		P.Growth = Random.FRandRange(0.3f, 1.3f);	// width of the fan against its length
		P.Opacity = Random.FRandRange(0.25f, 0.75f);
		P.Drag = 0.f;
		P.Spin = 0.f;
		P.Dirt = Dirt * Random.FRandRange(0.f, 0.3f);
		P.Kind = Burst;
		P.Cell = Random.RandRange(0, 3);
		Add(P);
	}
	if (Random.FRand() < 0.24f)
	{
		FParcel P;
		P.Position = Hit.ImpactPoint + Normal * 8.f + Random.GetUnitVector() * 6.f;
		P.Velocity = Bounce * Random.FRandRange(40.f, 190.f) + FVector(0, 0, Random.FRandRange(35.f, 130.f));
		P.Age = 0.f;
		P.Life = Random.FRandRange(0.8f, 2.6f);
		P.Size = Random.FRandRange(6.f, 16.f);
		P.Growth = Random.FRandRange(16.f, 60.f);
		P.Opacity = 0.014f + 0.060f * FMath::Square(Random.FRand());
		P.Drag = 2.4f;
		P.Spin = Random.FRandRange(0.f, 6.28f);
		P.Dirt = Dirt * 0.15f;
		P.Kind = Mist;
		P.Cell = Random.FRand() < 0.4f ? Random.RandRange(0, 3) : Random.RandRange(4, 7);
		if (P.Cell > 3)
		{
			P.Opacity = Random.FRandRange(0.07f, 0.24f);
			P.Life *= 0.5f;
			P.Size = Random.FRandRange(4.f, 9.f);
			P.Growth = Random.FRandRange(8.f, 22.f);
		}
		else if (P.Cell == 3)
		{
			// A few large, faint puffs make the haze that hangs over the pigs.
			P.Size = Random.FRandRange(18.f, 34.f);
			P.Growth = Random.FRandRange(25.f, 50.f);
			P.Opacity = 0.020f;
			P.Life *= 1.5f;
		}
		Add(P);
	}
}

void UWaterSpray::Chip(const FHitResult& Hit, const FVector& Velocity, float Dirt)
{
	const FVector Normal = Hit.ImpactNormal, Slide = FVector::VectorPlaneProject(Velocity.GetSafeNormal(), Normal);
	FParcel P;
	P.Position = Hit.ImpactPoint + Normal * 1.5f + Random.GetUnitVector() * 3.f;
	P.Velocity = (Normal * Random.FRandRange(0.4f, 1.1f) + Slide * Random.FRandRange(0.1f, 0.9f) + Random.GetUnitVector() * 0.45f) * Random.FRandRange(70.f, 260.f);
	P.Age = 0.f;
	P.Life = 1.2f;
	P.Size = 0.6f + 2.1f * FMath::Pow(Random.FRand(), 3.f);
	P.Growth = 0.f;
	P.Opacity = 1.f;
	P.Drag = 0.5f;
	P.Spin = 0.f;
	P.Dirt = 1.f;
	P.Kind = Drops;
	P.Cell = Random.RandRange(0, 3);
	Add(P);
}

void UWaterSpray::Drip(const FVector& Position, float Dirt)
{
	FParcel P;
	P.Position = Position;
	P.Velocity = Random.GetUnitVector() * 12.f + FVector(0, 0, -30.f);
	P.Age = 0.f;
	P.Life = 0.6f;
	P.Size = Random.FRandRange(1.2f, 3.f);
	P.Growth = 3.f;
	P.Opacity = 0.8f;
	P.Drag = 0.2f;
	P.Spin = 0.f;
	P.Dirt = Dirt;
	P.Kind = Drops;
	P.Cell = Random.RandRange(0, 3);
	Add(P);
}

void UWaterSpray::Shed(const FVector& Center, const FVector& Extent, float Amount)
{
	const int32 Num = FMath::RoundToInt(Amount * 14.f);
	for (int32 i = 0; i < Num; ++i)
	{
		FParcel P;
		const FVector Out = (Random.GetUnitVector() + FVector(0, 0, 0.4f)).GetSafeNormal();
		P.Position = Center + Out * Extent * 0.8f;
		P.Velocity = Out * Random.FRandRange(80.f, 330.f);
		P.Age = 0.f;
		P.Life = Random.FRandRange(0.3f, 0.7f);
		P.Size = 1.f + 4.5f * FMath::Square(Random.FRand());
		P.Growth = 4.f;
		P.Opacity = 0.6f;
		P.Drag = 1.2f;
		P.Spin = 0.f;
		P.Dirt = 0.25f;
		P.Kind = Drops;
		P.Cell = Random.RandRange(0, 3);
		Add(P);
	}
}

void UWaterSpray::Simulate(float DeltaTime, bool bOn, const FVector& Nozzle, const FVector& Direction, const FVector& Eye)
{
	HitStrength = 0.f;
	if (DeltaTime <= 0.f)
	{
		return;
	}
	// Water already in the air follows a sweep part of the way. A real jet is short-lived enough that it bends rather than kinks.
	const bool bSweep = bOn && bWasOn && FVector::Dist(LastNozzle, Nozzle) < 100.f;
	const FQuat Turn = bSweep ? FQuat::Slerp(FQuat::Identity, FQuat::FindBetweenNormals(LastDirection, Direction), 0.75f) : FQuat::Identity;
	const FVector Pivot = LastNozzle;
	const FVector Shift = bSweep ? (Nozzle - LastNozzle) * 0.75f : FVector::ZeroVector;
	// Existing water first, so new water is not moved twice.
	FCollisionQueryParams Query(SCENE_QUERY_STAT(Water), false, GetOwner());
	Query.bReturnPhysicalMaterial = false;
	FVector Landed = FVector::ZeroVector;
	TArray<TPair<FHitResult, FParcel>> Hits;
	for (int32 i = Parcels.Num() - 1; i >= 0; --i)
	{
		FParcel& P = Parcels[i];
		P.Age += DeltaTime;
		if (P.Kind == Jet && bSweep)
		{
			P.Position = Pivot + Turn.RotateVector(P.Position - Pivot) + Shift;
			P.Velocity = Turn.RotateVector(P.Velocity);
		}
		const FVector From = P.Position;
		const float Air = P.Kind == Jet ? P.Drag * FMath::Clamp(P.Age * 3.f, 0.f, 1.6f) : P.Drag;
		P.Velocity *= FMath::Exp(-Air * DeltaTime);
		P.Velocity.Z -= (P.Kind == Mist ? 12.f : 981.f) * DeltaTime;
		if (P.Kind != Burst)	// a crown stays rooted where the jet lands
		{
			P.Position += P.Velocity * DeltaTime;
			P.Size += P.Growth * DeltaTime;
		}
		bool bDead = P.Age > P.Life || P.Position.Z < -30.f;
		if (!bDead && P.Kind == Jet)
		{
			FHitResult Hit;
			if (GetWorld()->LineTraceSingleByChannel(Hit, From, P.Position, ECC_Visibility, Query))
			{
				Hits.Emplace(Hit, P);
				bDead = true;
			}
			else if (Random.FRand() < DeltaTime * 1.5f * FMath::Clamp(P.Age * 3.f, 0.f, 1.f))
			{
				// The jet frays into hanging mist.
				P.Kind = Mist;
				P.Life = P.Age + Random.FRandRange(0.6f, 2.0f);
				P.Velocity *= 0.35f;
				P.Drag = 2.6f;
				P.Opacity = 0.05f;
				P.Growth = 48.f;
				P.Spin = Random.FRandRange(0.f, 6.28f);
			}
		}
		else if (!bDead && P.Kind == Drops && P.Position.Z < 1.f)
		{
			if (P.Dirt > 0.1f && Floor.IsValid() && Random.FRand() < 0.5f)
			{
				Floor->Runoff(P.Position, P.Dirt, 0.4f);
			}
			bDead = true;
		}
		if (bDead)
		{
			Parcels.RemoveAtSwap(i, EAllowShrinking::No);
		}
	}
	for (const TPair<FHitResult, FParcel>& H : Hits)
	{
		const FHitResult& Hit = H.Key;
		const float Amount = 1.f / JetRate;
		float Dirt = 0.f;
		if (APig* Pig = Cast<APig>(Hit.GetActor()))
		{
			Dirt = Pig->GetDirtAt(Hit);
			Pig->OnWater(Hit, H.Value.Velocity.GetSafeNormal(), Amount * 1.25f);
			bHitPig = true;
			HitDirt = FMath::Lerp(HitDirt, Dirt, 0.04f);
			if (Random.FRand() < 0.30f * FMath::Square(Dirt))
			{
				Chip(Hit, H.Value.Velocity, Dirt);
			}
			// Most of the water sheets down the pig and pours off underneath it.
			if (Floor.IsValid() && Random.FRand() < 0.10f)
			{
				Floor->Runoff(FVector(FVector2D(Hit.ImpactPoint) + FVector2D(Random.GetUnitVector()) * 26.f, 0.f), Dirt, 1.f);
			}
		}
		else if (APen* Pen = Cast<APen>(Hit.GetActor()))
		{
			Dirt = 0.6f * Pen->OnWater(Hit, H.Value.Velocity, Amount * 1.25f);
			bHitPig = false;
		}
		Splash(Hit, H.Value.Velocity, Dirt, 1.f);
		Landed += Hit.ImpactPoint;
	}
	if (Hits.Num())
	{
		HitPoint = Landed / Hits.Num();
		HitStrength = FMath::Min(1.f, Hits.Num() * 1.2f / (JetRate * DeltaTime));
	}

	if (HitStrength > 0.f)
	{
		// Spray carries back to the camera: a few drops fall through the whole picture, some close to the lens.
		const FVector Ahead = (HitPoint - Eye).GetSafeNormal(), Right = FVector::CrossProduct(FVector::UpVector, Ahead).GetSafeNormal(), Up = FVector::CrossProduct(Ahead, Right);
		for (float n = 1100.f * DeltaTime * HitStrength; n > Random.FRand(); n -= 1.f)
		{
			const float Far = 60.f + 260.f * Random.FRand();
			FParcel P;
			P.Position = Eye + Ahead * Far + Right * Far * Random.FRandRange(-0.75f, 0.75f) + Up * Far * Random.FRandRange(-0.1f, 0.5f);
			// They all come from the same splash, so they fly outward from it and fall together.
			P.Velocity = (P.Position - HitPoint).GetSafeNormal() * Random.FRandRange(60.f, 260.f) + Random.GetUnitVector() * 25.f - FVector(0, 0, Random.FRandRange(60.f, 220.f));
			P.Age = 0.f;
			P.Life = Random.FRandRange(0.3f, 0.7f);
			P.Size = 3.f + 17.f * FMath::Square(Random.FRand());	// one sprite holds a dozen scattered drops
			P.Growth = 0.f;
			P.Opacity = 0.45f + 0.55f * Random.FRand();
			P.Drag = 0.8f;
			P.Spin = 0.f;
			P.Dirt = 0.f;
			P.Kind = Drops;
			P.Cell = Random.RandRange(0, 3);
			Add(P);
		}
	}
	if (!Floor.IsValid())
	{
		Floor = *TActorIterator<APen>(GetWorld());
	}
	if (!bWasOn || FVector::Dist(LastNozzle, Nozzle) > 100.f)
	{
		LastNozzle = Nozzle;
		LastDirection = Direction;
	}
	if (bOn)
	{
		Emit(DeltaTime, Nozzle, Direction);
	}
	bWasOn = bOn;
	LastNozzle = Nozzle;
	LastDirection = Direction;
	Draw(Eye);
}

void UWaterSpray::Draw(const FVector& Eye)
{
	const int32 Num = Parcels.Num();
	for (int32 i = 0; i < Num; ++i)
	{
		const FParcel& P = Parcels[i];
		const FVector ToEye = (Eye - P.Position).GetSafeNormal();
		FVector Along = FVector::VectorPlaneProject(P.Velocity, ToEye);
		const float Seen = Along.Size();
		float Length = P.Size, Width = P.Size;
		FVector Side, Middle = P.Position;
		// Things right in front of the lens would cover the view.
		const float Near = FMath::Clamp((FVector::Dist(Eye, P.Position) - (P.Kind == Jet ? 14.f : P.Kind == Mist ? 80.f : 35.f)) / (P.Kind == Jet ? 30.f : P.Kind == Mist ? 200.f : 70.f), 0.f, 1.f);
		float Alpha = P.Opacity * Near;
		if (P.Kind == Jet || P.Kind == Drops)
		{
			Along = Seen > 1.f ? Along / Seen : FVector::CrossProduct(ToEye, FVector::RightVector).GetSafeNormal();
			Side = FVector::CrossProduct(ToEye, Along);
			Length += Seen * Shutter * (P.Kind == Jet ? 0.5f : P.Dirt > 0.99f ? 0.08f : 0.16f + 0.55f * FMath::Frac(P.Life * 97.f));
			Alpha *= FMath::Clamp((P.Life - P.Age) / (P.Life * 0.4f), 0.f, 1.f);
			if (P.Kind == Jet)
			{
				Length = FMath::Max(Length, Width * 2.2f);
				// Far out no single sprite may stand out, so the end of the jet is one fine cloud.
				const float Out = FMath::Clamp((P.Age - 0.09f) * 5.f, 0.f, 1.f);
				Alpha = FMath::Min(Alpha, FMath::Lerp(1.f, 0.27f, Out)) * FMath::Lerp(1.f, P.Spin, FMath::Clamp(0.3f + P.Age * 40.f, 0.f, 1.f) * FMath::Clamp(1.2f - P.Age * 2.6f, 0.15f, 1.f)) * FMath::Pow(FMath::Min(1.f, 2.4f / P.Size), 0.95f);
			}
		}
		else if (P.Kind == Burst)
		{
			Along = Seen > 1.f ? Along / Seen : FVector::UpVector;
			Side = FVector::CrossProduct(ToEye, Along);
			const float Straight = FMath::Clamp(Seen / FMath::Max(1.f, P.Velocity.Size()), 0.4f, 1.f);
			Length = (P.Size + P.Velocity.Size() * P.Age * 0.5f) * Straight;
			Width = (P.Size + P.Velocity.Size() * P.Age * 0.5f) * P.Growth;
			Middle += Along * Length * 0.88f;
			Alpha *= 1.f - FMath::Square(P.Age / P.Life);
		}
		else
		{
			const FVector X = FVector::CrossProduct(FVector::UpVector, ToEye).GetSafeNormal(), Y = FVector::CrossProduct(ToEye, X);
			const float S = FMath::Sin(P.Spin), K = FMath::Cos(P.Spin);
			Along = X * K + Y * S;
			Side = Y * K - X * S;
			const float Left = 1.f - P.Age / P.Life;
			Alpha *= FMath::Min(1.f, P.Age * 6.f + 0.2f) * FMath::Min(1.f, Left * 1.8f);
		}
		if (P.Kind == Burst)
		{
			Width = FMath::Min(Width, Length * 1.5f);
		}
		// Every other sprite is mirrored, so the few pictures there are do not repeat visibly.
		const FVector A = Along * Length, B = Side * Width * (int32(P.Life * 1000.f) & 1 ? 1.f : -1.f);
		const int32 k = i * 4;
		V[k] = Middle - A - B;
		V[k + 1] = Middle + A - B;
		V[k + 2] = Middle + A + B;
		V[k + 3] = Middle - A + B;
		// Cells above 3 are mist drawn with the drop sprites: a cloud of fine drops instead of a smooth puff.
		const double U0 = (P.Cell & 3) * 0.25, V0 = (P.Cell > 3 ? int32(Drops) : int32(P.Kind)) * 0.25;
		UV[k] = FVector2D(U0, V0);
		UV[k + 1] = FVector2D(U0 + 0.25, V0);
		UV[k + 2] = FVector2D(U0 + 0.25, V0 + 0.25);
		UV[k + 3] = FVector2D(U0, V0 + 0.25);
		const FColor Color(uint8(P.Dirt * 255.f), uint8(int32(P.Kind) * 80), uint8(FMath::Clamp(P.Size * 4.f, 0.f, 255.f)), uint8(FMath::Clamp(Alpha, 0.f, 1.f) * 255.f));
		for (int32 j = 0; j < 4; ++j)
		{
			C[k + j] = Color;
			N[k + j] = ToEye;
		}
	}
	// Collapse the unused sprites.
	int32& LastNum = Drawn;
	for (int32 i = Num * 4; i < FMath::Max(LastNum, Num) * 4; ++i)
	{
		V[i] = Num ? V[0] : FVector::ZeroVector;
		C[i].A = 0;
	}
	LastNum = Num;
	UpdateMeshSection(0, V, N, UV, C, T);
}
