import pandas as pd
import random
from app import db, Product

# Load dataset
df = pd.read_csv('styles.csv')

# Optional: limit to 10k
df = df.head(10000)

# Clear old products
Product.query.delete()
db.session.commit()

for _, row in df.iterrows():
    try:
        product = Product(
            name=row['productDisplayName'],
            price=round(random.uniform(10, 200), 2),
            category=row['masterCategory'],
            subcategory=row['subCategory'],
            image=f"images/products/{row['id']}.jpg"
        )

        db.session.add(product)

    except Exception as e:
        continue

db.session.commit()

print("✅ Products imported successfully!")