#include "Pen.h"

#include "Components/StaticMeshComponent.h"
#include "Engine/TextureRenderTarget2D.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "WashPaint.h"

namespace
{
	// Places where the floor's dirt is tracked, cm apart.
	constexpr int32 Cols = 24, Rows = 36;
	constexpr float Spot = 25.f;
}

APen::APen()
{
	PrimaryActorTick.bCanEverTick = true;
	Floor = CreateDefaultSubobject<UStaticMeshComponent>(TEXT("Floor"));
	RootComponent = Floor;
	Paint = CreateDefaultSubobject<UWashPaint>(TEXT("Paint"));
}

void APen::BeginPlay()
{
	Super::BeginPlay();
	Paint->CleanAt = 1.4f;
	Paint->Drain = 0.986f;	// brown water lies on the floor for several seconds
	Paint->Setup(FIntPoint(1024, 1536), LoadObject<UMaterialInterface>(nullptr, TEXT("/Game/Materials/M_FloorBrush")));
	for (int32 x = 0; x < Cols; ++x)
	{
		for (int32 y = 0; y < Rows; ++y)
		{
			Paint->Samples.Add(FVector(Spot * (x + 0.5f), -Spot * (y + 0.5f), 0));
			Paint->SampleWash.Add(StartWash);
		}
	}
	if (UMaterialInstanceDynamic* M = Floor->CreateDynamicMaterialInstance(0))
	{
		M->SetTextureParameterValue(TEXT("Wash"), Paint->Target);
		M->SetScalarParameterValue(TEXT("StartWash"), StartWash);
	}
}

float APen::OnWater(const FHitResult& Hit, const FVector& Velocity, float Amount)
{
	if (Hit.ImpactNormal.Z < 0.5f)
	{
		return 0.f;
	}
	const FVector P = Hit.ImpactPoint - GetActorLocation();
	const int32 i = FMath::Clamp(int32(P.X / Spot), 0, Cols - 1) * Rows + FMath::Clamp(int32(-P.Y / Spot), 0, Rows - 1);
	float Dirt = FMath::Clamp(1.f - Paint->SampleWash[i], 0.f, 1.f);
	// The spot itself is clean at once. What counts is the sludge the sheet of water runs into next.
	const FVector Next = P + FVector(Velocity.X, Velocity.Y, 0).GetSafeNormal() * 34.f;
	Dirt = FMath::Max(Dirt, FMath::Clamp(1.f - Paint->SampleWash[FMath::Clamp(int32(Next.X / Spot), 0, Cols - 1) * Rows + FMath::Clamp(int32(-Next.Y / Spot), 0, Rows - 1)], 0.f, 1.f));
	// The jet pushes a sheet of water ahead of itself, so it rinses beyond the point of impact.
	const FVector Push = FVector(Velocity.X, Velocity.Y, 0).GetSafeNormal();
	FWashBrush B;
	B.Position = P + Push * 12.f;
	B.Radius = 24.f;
	B.Wash = 30.f * Amount;
	B.Wet = 20.f * Amount;
	B.Silt = -5.f * Amount;	// and pushes brown water out of the way
	Paint->Paint(B, true);
	// What it scours off rolls away ahead of it.
	WaveDebt += Dirt * Amount * 110.f;
	for (; WaveDebt > 1.f; WaveDebt -= 1.f)
	{
		if (Waves < 70)
		{
			const FVector2D Out = (FVector2D(Push) + FVector2D(FMath::VRand()) * 0.9f).GetSafeNormal();
			FStream S{ FVector2D(P) + FVector2D(Push) * 26.f + Out * 10.f, Out * FMath::FRandRange(40.f, 130.f), FMath::FRandRange(6.f, 12.f), 1.f, FMath::FRandRange(0.6f, 1.4f), FMath::FRandRange(0.f, 200.f), true };
			Streams.Add(S);
			++Waves;
		}
	}
	return Dirt;
}

void APen::Runoff(const FVector& Place, float Dirt, float Amount)
{
	if (Dirt < 0.05f)
	{
		return;
	}
	const FVector2D P(Place - GetActorLocation());
	// Drops that land close together feed the same stream.
	for (FStream& S : Streams)
	{
		if (!S.bWave && FVector2D::DistSquared(S.P, P) < 100.f)
		{
			S.Silt = FMath::Min(1.f, FMath::Lerp(S.Silt, Dirt, 0.2f) + 0.02f);
			S.Left = FMath::Min(6.f, S.Left + 0.5f * Amount);
			return;
		}
	}
	if (Streams.Num() - Waves < 70)
	{
		Streams.Add({ P, FVector2D(FMath::VRand()) * 14.f, FMath::FRandRange(2.f, 5.5f), Dirt, FMath::FRandRange(1.5f, 4.5f) * FMath::Min(1.f, 0.5f + Amount), FMath::FRandRange(0.f, 200.f) });
	}
}

void APen::Tick(float DeltaTime)
{
	Super::Tick(DeltaTime);
	const float Dt = FMath::Min(DeltaTime, 0.05f);
	for (int32 i = Streams.Num() - 1; i >= 0; --i)
	{
		FStream& S = Streams[i];
		S.Phase += Dt * 0.7f;
		// The floor falls slightly towards the gutter along the right wall. Trowel marks push the water from side to side.
		S.V += (FVector2D(9.f, 3.f) + FVector2D(FMath::PerlinNoise1D(S.Phase), FMath::PerlinNoise1D(S.Phase + 57.f)) * 70.f) * Dt;
		S.V *= FMath::Exp(-(S.bWave ? 2.4f : 1.1f) * Dt);
		S.P += S.V * Dt;
		S.P.X = FMath::Clamp(S.P.X, 3.0, 597.0);
		S.P.Y = FMath::Clamp(S.P.Y, -897.0, -3.0);
		S.Radius = FMath::Min(13.f, S.Radius + (S.bWave ? 6.f : 1.9f) * Dt);
		S.Left -= Dt;
		FWashBrush B;
		B.Position = FVector(S.P, 0.f);
		B.Radius = S.Radius;
		B.Wet = 2.5f * Dt;
		B.Silt = (S.bWave ? 11.f : 1.5f) * S.Silt * FMath::Min(1.f, S.Left) * Dt;
		Paint->Paint(B);
		if (S.Left <= 0.f)
		{
			Waves -= S.bWave;
			Streams.RemoveAtSwap(i, EAllowShrinking::No);
		}
	}
}

void APen::SetStartWash(float Wash)
{
	for (float& S : Paint->SampleWash)
	{
		S += Wash - StartWash;
	}
	StartWash = Wash;
	if (UMaterialInstanceDynamic* M = Cast<UMaterialInstanceDynamic>(Floor->GetMaterial(0)))
	{
		M->SetScalarParameterValue(TEXT("StartWash"), Wash);
	}
}
