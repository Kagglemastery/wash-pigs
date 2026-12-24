#include "WashPaint.h"

#include "Engine/TextureRenderTarget2D.h"
#include "Kismet/KismetRenderingLibrary.h"
#include "Materials/MaterialInstanceDynamic.h"

namespace
{
	// Each brush drawn in a frame needs its own material instance, because draws run later on the render thread.
	constexpr int32 MaxBrushesPerFrame = 4;
}

UWashPaint::UWashPaint()
{
	PrimaryComponentTick.bCanEverTick = true;
	PrimaryComponentTick.TickGroup = TG_PostUpdateWork;
}

void UWashPaint::Setup(FIntPoint Size, UMaterialInterface* Brush)
{
	Target = NewObject<UTextureRenderTarget2D>(this);
	Target->RenderTargetFormat = RTF_RGBA16f;
	Target->ClearColor = FLinearColor::Black;
	Target->bAutoGenerateMips = false;
	Target->Filter = TF_Bilinear;
	Target->InitAutoFormat(Size.X, Size.Y);
	Target->UpdateResourceImmediate(true);
	for (int32 i = 0; i < MaxBrushesPerFrame; ++i)
	{
		Brushes.Add(UMaterialInstanceDynamic::Create(Brush, this));
	}
}

void UWashPaint::Paint(const FVector& Position, float Radius, float Strength)
{
	for (FBrush& B : Queue)
	{
		if (FVector::DistSquared(B.Position, Position) < FMath::Square(Radius * 0.5f))
		{
			const float Sum = B.Strength + Strength;
			B.Position = FMath::Lerp(B.Position, Position, Strength / Sum);
			B.Strength = Sum;
			return;
		}
	}
	if (Queue.Num() < 64)
	{
		Queue.Add({ Position, Radius, Strength });
	}
}

float UWashPaint::GetCleanShare() const
{
	int32 Clean = 0;
	for (const float W : SampleWash)
	{
		Clean += W >= 1.f;
	}
	return Samples.Num() ? float(Clean) / Samples.Num() : 0.f;
}

void UWashPaint::TickComponent(float DeltaTime, ELevelTick TickType, FActorComponentTickFunction* ThisTickFunction)
{
	Super::TickComponent(DeltaTime, TickType, ThisTickFunction);
	const int32 Num = FMath::Min(Queue.Num(), MaxBrushesPerFrame);
	for (int32 i = 0; i < Num; ++i)
	{
		const FBrush& B = Queue[i];
		UMaterialInstanceDynamic* M = Brushes[i];
		M->SetVectorParameterValue(TEXT("Brush"), FLinearColor(B.Position.X, B.Position.Y, B.Position.Z, B.Radius));
		M->SetScalarParameterValue(TEXT("Strength"), B.Strength);
		UKismetRenderingLibrary::DrawMaterialToRenderTarget(this, Target, M);
		for (int32 s = 0; s < Samples.Num(); ++s)
		{
			const float D = FVector::Dist(Samples[s], B.Position) / B.Radius;
			SampleWash[s] += B.Strength * FMath::Square(FMath::Max(0.f, 1.f - D * D));
		}
	}
	Queue.RemoveAt(0, Num, EAllowShrinking::No);
}
