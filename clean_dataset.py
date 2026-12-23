
import pandas as pd

# 1. Load the original dataset
file_path = "dataset/Consumer_Complaints.csv"
df = pd.read_csv(file_path)

print("Original records:", len(df))

# 2. Identify the complaint text column
text_column = "Consumer complaint narrative"

# 3. Create a temporary cleaning key
# This does not change the original complaint text.
df["_cleaning_key"] = df[text_column].astype("string").str.strip()

# 4. Remove missing and empty complaint narratives
df = df.dropna(subset=[text_column]).copy()
df = df[df["_cleaning_key"] != ""].copy()

# 5. Remove exact duplicate narratives
df = df.drop_duplicates(
    subset=["_cleaning_key"],
    keep="first"
).copy()

# 6. Remove our temporary column
df = df.drop(columns=["_cleaning_key"])

# 7. Save the cleaned dataset
output_path = "dataset/cleaned_complaints.csv"
df.to_csv(output_path, index=False)

# 8. Display the results
print("\n========== CLEANING RESULTS ==========")
print("Final records:", len(df))
print("Remaining blank narratives:",
      df[text_column].isna().sum())
print("Duplicate narratives:",
      df[text_column].duplicated().sum())
print("Unique product categories:",
      df["Product"].nunique())

print("\nCleaned dataset saved successfully!")
print("Location:", output_path)
