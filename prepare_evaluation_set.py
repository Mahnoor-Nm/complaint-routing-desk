
import pandas as pd

DATASET_PATH = "dataset/cleaned_complaints.csv"
OUTPUT_PATH = "dataset/evaluation_30.csv"

df = pd.read_csv(DATASET_PATH)

# Recreate and exclude the diagnostic examples.
diagnostic_indices = set()

for _, group in df.groupby("Product"):
    selected = group["Consumer complaint narrative"].sample(
        n=min(5, len(group)),
        random_state=42
    )
    diagnostic_indices.update(selected.index)

remaining = df.drop(index=diagnostic_indices)

# Select up to 30 complaints from each category.
evaluation_parts = []

for category, group in remaining.groupby("Product"):
    sample_count = min(30, len(group))

    selected = group.sample(
        n=sample_count,
        random_state=2026
    )

    evaluation_parts.append(selected)

evaluation = pd.concat(evaluation_parts)

# Shuffle the evaluation set.
evaluation = evaluation.sample(
    frac=1,
    random_state=2028
).reset_index(drop=True)

evaluation = evaluation[
    [
        "Complaint ID",
        "Product",
        "Consumer complaint narrative"
    ]
]

evaluation.to_csv(OUTPUT_PATH, index=False)

print("Evaluation dataset created successfully!")
print("Total complaints:", len(evaluation))
print("Categories represented:", evaluation["Product"].nunique())
print("\nComplaints per category:")
print(evaluation["Product"].value_counts().to_string())
print("\nDiagnostic examples excluded:", len(diagnostic_indices))
print("Saved to:", OUTPUT_PATH)
