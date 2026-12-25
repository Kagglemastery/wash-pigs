#include "WashPaint.h"

#include "Engine/TextureRenderTarget2D.h"
#include "Kismet/KismetRenderingLibrary.h"
#include "Materials/MaterialInstanceDynamic.h"

namespace
{
	constexpr int32 PerDraw = 16;	// brushes in one draw, the same as in the brush materials
	constexpr int32 MaxDraws = 4;	// each draw in a frame needs its own material instance, because draws run later on the render thread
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
	for (int32 i = 0; i < MaxDraws; ++i)
	{
		Brushes.Add(UMaterialInstanceDynamic::Create(Brush, this));
		if (Hard > 0.f)
		{
			Brushes.Last()->SetScalarParameterValue(TEXT("Hard"), Hard);
		}
	}
	UMaterialInstanceDynamic* M = UMaterialInstanceDynamic::Create(LoadObject<UMaterialInterface>(nullptr, TEXT("/Game/Materials/M_WashFade")), this);
	M->SetScalarParameterValue(TEXT("Drain"), Drain);
	Fade = M;
}

void UWashPaint::Paint(const FWashBrush& Brush, bool bFirst)
{
	// With much to paint, strokes merge more readily, so none is lost.
	const float Reach = Queue.Num() < PerDraw * MaxDraws / 2 ? 0.3f : 0.6f;
	for (FWashBrush& B : Queue)
	{
		if (FMath::IsNearlyEqual(B.Radius, Brush.Radius, 0.5f) && FVector::DistSquared(B.Position, Brush.Position) < FMath::Square(Brush.Radius * Reach))
		{
			B.Wash += Brush.Wash;
			B.Wet += Brush.Wet;
			B.Silt += Brush.Silt;
			if (bFirst)
			{
				Swap(B, Queue[0]);
			}
			return;
		}
	}
	if (bFirst)
	{
		Queue.Insert(Brush, 0);
	}
	else if (Queue.Num() < PerDraw * MaxDraws * 2)
	{
		Queue.Add(Brush);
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
	static const TArray<FName> Places = [] { TArray<FName> A; for (int32 i = 0; i < PerDraw; ++i) { A.Add(*FString::Printf(TEXT("A%d"), i)); } return A; }();
	static const TArray<FName> Powers = [] { TArray<FName> A; for (int32 i = 0; i < PerDraw; ++i) { A.Add(*FString::Printf(TEXT("S%d"), i)); } return A; }();

	Drying = Queue.Num() ? 25.f : Drying - DeltaTime;
	FadeTimer += DeltaTime;
	if (Drying > 0.f && FadeTimer > 0.1f && Fade)
	{
		FadeTimer = 0.f;
		UKismetRenderingLibrary::DrawMaterialToRenderTarget(this, Target, Fade);
	}
	const int32 Num = FMath::Min(Queue.Num(), PerDraw * MaxDraws);
	for (int32 Draw = 0; Draw * PerDraw < Num; ++Draw)
	{
		UMaterialInstanceDynamic* M = Brushes[Draw];
		for (int32 i = 0; i < PerDraw; ++i)
		{
			const int32 k = Draw * PerDraw + i;
			const FWashBrush B = k < Num ? Queue[k] : FWashBrush{ FVector(0, 0, -10000) };
			M->SetVectorParameterValue(Places[i], FLinearColor(B.Position.X, B.Position.Y, B.Position.Z, B.Radius));
			M->SetVectorParameterValue(Powers[i], FLinearColor(B.Wash, B.Wet, B.Silt, 0.f));
		}
		UKismetRenderingLibrary::DrawMaterialToRenderTarget(this, Target, M);
	}
	for (int32 i = 0; i < Num; ++i)
	{
		const FWashBrush& B = Queue[i];
		for (int32 s = 0; s < Samples.Num(); ++s)
		{
			if (FVector::DistSquared(Samples[s], B.Position) < FMath::Square(B.Radius * 0.85f))
			{
				SampleWash[s] += B.Wash / CleanAt;
			}
		}
	}
	Queue.RemoveAt(0, Num, EAllowShrinking::No);
}
