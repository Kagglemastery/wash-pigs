#include "Pen.h"

#include "Components/StaticMeshComponent.h"
#include "Engine/TextureRenderTarget2D.h"
#include "Materials/MaterialInstanceDynamic.h"
#include "WashPaint.h"

APen::APen()
{
	Floor = CreateDefaultSubobject<UStaticMeshComponent>(TEXT("Floor"));
	RootComponent = Floor;
	Paint = CreateDefaultSubobject<UWashPaint>(TEXT("Paint"));
}

void APen::BeginPlay()
{
	Super::BeginPlay();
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
	Paint->Paint(B);
	return Dirt;
}

void APen::SetStartWash(float Wash)
{
	if (UMaterialInstanceDynamic* M = Cast<UMaterialInstanceDynamic>(Floor->GetMaterial(0)))
	{
		M->SetScalarParameterValue(TEXT("StartWash"), Wash);
	}
}
