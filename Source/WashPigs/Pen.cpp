#include "Pen.h"

#include "Components/StaticMeshComponent.h"
#include "Engine/TextureRenderTarget2D.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "WashPaint.h"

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
	Paint->Drain = 0.986f;	// brown water lies on the floor for several seconds
	Paint->Setup(FIntPoint(1024, 1536), LoadObject<UMaterialInterface>(nullptr, TEXT("/Game/Materials/M_FloorBrush")));
	for (int32 x = 0; x < 12; ++x)
	{
		for (int32 y = 0; y < 18; ++y)
		{
			Paint->Samples.Add(FVector(25 + 50 * x, -25 - 50 * y, 0));
			Paint->SampleWash.Add(0.f);
		}
	}
	if (UMaterialInstanceDynamic* M = Floor->CreateDynamicMaterialInstance(0))
	{
		M->SetTextureParameterValue(TEXT("Wash"), Paint->Target);
	}
}

float APen::OnWater(const FHitResult& Hit, const FVector& Velocity, float Amount)
{
	if (Hit.ImpactNormal.Z < 0.5f)
	{
		return 0.f;
	}
	const FVector P = Hit.ImpactPoint - GetActorLocation();
	const int32 i = FMath::Clamp(int32(P.X / 50), 0, 11) * 18 + FMath::Clamp(int32(-P.Y / 50), 0, 17);
	const float Dirt = FMath::Clamp(1.f - Paint->SampleWash[i], 0.f, 1.f);
	// The jet pushes a sheet of water ahead of itself, so it rinses beyond the point of impact.
	const FVector Push = FVector(Velocity.X, Velocity.Y, 0).GetSafeNormal();
	FWashBrush B;
	B.Position = P + Push * 7.f;
	B.Radius = 15.f;
	B.Wash = 16.f * Amount;
	B.Wet = 20.f * Amount;
	B.Silt = -5.f * Amount;	// and pushes brown water out of the way
	Paint->Paint(B);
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
		if (FVector2D::DistSquared(S.P, P) < 100.f)
		{
			S.Silt = FMath::Min(1.f, FMath::Lerp(S.Silt, Dirt, 0.2f) + 0.02f);
			S.Left = FMath::Min(6.f, S.Left + 0.5f * Amount);
			return;
		}
	}
	if (Streams.Num() < 70)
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
		S.V *= FMath::Exp(-1.1f * Dt);
		S.P += S.V * Dt;
		S.P.X = FMath::Clamp(S.P.X, 3.0, 597.0);
		S.P.Y = FMath::Clamp(S.P.Y, -897.0, -3.0);
		S.Radius = FMath::Min(13.f, S.Radius + 1.9f * Dt);
		S.Left -= Dt;
		FWashBrush B;
		B.Position = FVector(S.P, 0.f);
		B.Radius = S.Radius;
		B.Wet = 2.5f * Dt;
		B.Silt = 1.5f * S.Silt * FMath::Min(1.f, S.Left) * Dt;
		Paint->Paint(B);
		if (S.Left <= 0.f)
		{
			Streams.RemoveAtSwap(i, EAllowShrinking::No);
		}
	}
}

void APen::SetStartWash(float Wash)
{
	if (UMaterialInstanceDynamic* M = Cast<UMaterialInstanceDynamic>(Floor->GetMaterial(0)))
	{
		M->SetScalarParameterValue(TEXT("StartWash"), Wash);
	}
}
