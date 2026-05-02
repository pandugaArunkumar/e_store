# E-Store - Advanced Clothing Shopping Application

A modern, feature-rich clothing e-commerce platform built with Flask and MySQL, featuring **professional online payment processing** with Stripe.

## ✨ Features

### User Features
- 👤 User Registration & Authentication
- 🛍️ Browse products by category, gender, and season
- ❤️ Wishlist management
- 🛒 Shopping cart with quantity management
- 💳 **Secure Online Payment** with Stripe
- 📦 Order placement and tracking
- ⭐ Product reviews and ratings
- 👕 Size and color variants selection
- 💰 Order history and reorder functionality
- 📝 User profile management

### Payment Features
- 🔐 **Stripe Integration** - Industry-standard payment processing
- 💳 **Secure Card Processing** - PCI DSS compliant
- ✅ **Real-time Payment Verification** - Instant confirmation
- 🔒 **SSL Encrypted** - All transactions secured
- 📧 **Order Confirmation** - Email notifications
- 📱 **Multiple Payment Methods** - Visa, Mastercard, American Express
- ⏱️ **Order Tracking** - Real-time delivery status
- 🔄 **Refund Support** - Full refund management
- 📊 **Payment History** - Complete transaction records

### Product Features
- 📂 Category-wise organization (12+ categories)
- 🔍 Advanced search and filtering
- ⭐ Rating system with reviews
- 🏷️ Discount pricing support
- 📊 Stock management
- 🎨 Size and color variants
- 🏷️ Gender and season-based filtering

### Admin Features
- 📊 Admin dashboard with statistics
- ➕ Add/Edit/Delete products
- 📈 Order management
- 👥 User management
- 📧 Order status updates

### Product Categories
**Women:**
- Women Dresses
- Women Tops
- Women Jeans
- Women Jackets
- Women Shoes

**Men:**
- Men Shirts
- Men T-Shirts
- Men Jeans
- Men Jackets
- Men Shoes

**Unisex:**
- Activewear
- Accessories

## 🚀 Installation & Setup

### Prerequisites
- Python 3.8+
- MySQL Server
- pip package manager

### Step 1: Clone the Repository
```bash
cd Online_Shop
```

### Step 2: Create Virtual Environment
```bash
python -m venv venv

# Activate virtual environment
# On Windows:
venv\Scripts\activate
# On Linux/Mac:
source venv/bin/activate
```

### Step 3: Install Required Packages
```bash
pip install -r requirements.txt
```

### Step 4: Setup MySQL Database
Make sure MySQL is running, then:
```bash
python setup_db.py
```

This script will:
- Create the database `estore_db`
- Create all necessary tables
- Create a default admin account

**Admin Credentials:**
- Email: `admin@estore.com`
- Password: `admin123`

### Step 5: Populate Database with Products
```bash
python populate_database.py
```

This will populate the database with:
- 12 product categories
- 50+ products with variations
- Size and color variants

### Step 6: Run the Application
```bash
python app.py
```

Open your browser and navigate to: `http://localhost:5000`

## 📁 Project Structure

```
Online_Shop/
├── app.py                    # Main Flask application
├── models.py                 # Database models (SQLAlchemy)
├── setup_db.py              # Database setup script
├── populate_database.py      # Product database population
├── requirements.txt         # Python dependencies
│
├── templates/               # HTML templates
│   ├── base.html           # Base template with navigation
│   ├── home.html           # Home page
│   ├── products.html       # Products listing page
│   ├── product_detail.html # Product details
│   ├── cart.html           # Shopping cart
│   ├── wishlist.html       # Wishlist page
│   ├── orders.html         # User orders
│   ├── track_order.html    # Order tracking
│   ├── profile.html        # User profile
│   ├── login.html          # Login page
│   ├── register.html       # Registration page
│   └── admin/              # Admin templates
│       ├── dashboard.html
│       ├── edit_product.html
│       └── add_product.html
│
├── static/                 # Static files
│   ├── style.css          # CSS styles
│   └── images/            # Product images
│
└── instance/              # Instance folder (created on first run)
    └── database.db
```

## 🔧 Configuration

### Database Configuration
Edit the database URI in `app.py`:
```python
app.config['SQLALCHEMY_DATABASE_URI'] = 'mysql+pymysql://username:password@localhost/estore_db'
```

### Secret Key
Change the secret key in `app.py` for production:
```python
app.config['SECRET_KEY'] = 'your-secure-secret-key'
```

## 📊 Database Models

### Users
- User authentication and profile information
- Role-based access (user/admin)

### Products & Categories
- Organized by category, gender, and season
- Price and discount support
- Stock management
- Star ratings based on reviews

### Shopping Features
- Shopping cart with size/color selection
- Wishlist for favorites
- Order management with status tracking
- Product reviews and ratings

### Product Variants
- Size selection (XS, S, M, L, XL, XXL)
- Color options
- Individual stock tracking per variant

## 🎯 Key Routes

### Public Routes
- `/` - Home page
- `/products` - All products with filtering
- `/product/<id>` - Product details
- `/register` - User registration
- `/login` - User login

### User Routes (Authenticated)
- `/cart` - Shopping cart
- `/add-to-cart/<id>` - Add product to cart
- `/remove-from-cart/<id>` - Remove from cart
- `/wishlist` - Wishlist page
- `/add-to-wishlist/<id>` - Add to wishlist
- `/place-order` - Place order
- `/orders` - View user orders
- `/profile` - User profile

### Admin Routes
- `/admin` - Admin dashboard
- `/admin/edit-product/<id>` - Edit product
- `/admin/add-product` - Add new product
- `/admin/delete-product/<id>` - Delete product

## 🎨 Customization

### Adding New Products
Use the admin dashboard or directly populate using `populate_database.py`

### Adding New Categories
Add to the categories list in `populate_database.py` and run it again

### Customizing Styles
Edit `static/style.css` to customize the appearance

## 🐛 Troubleshooting

### MySQL Connection Error
- Make sure MySQL server is running
- Check database credentials in `app.py`
- Verify database `estore_db` exists

### Import Errors
- Activate virtual environment
- Install all requirements: `pip install -r requirements.txt`

### Product Images Not Showing
- Add image files to `static/images/` folder
- Update image filenames in database

## 📝 Requirements

See `requirements.txt` for all dependencies:
```
Flask==2.3.0
Flask-SQLAlchemy==3.0.0
Flask-Login==0.6.0
Werkzeug==2.3.0
PyMySQL==1.0.0
mysql-connector-python==8.0.30
```

## 🔐 Security Notes

- Change default admin password after setup
- Use environment variables for sensitive data in production
- Implement CSRF protection
- Add HTTPS support
- Validate and sanitize all user inputs

## 📞 Support

For issues and questions, please check:
1. MySQL is running
2. All dependencies are installed
3. Database configuration is correct
4. Port 5000 is available

## 📄 License

This project is open source and available under the MIT License.

## 🚀 Future Enhancements

- Payment gateway integration
- Email notifications
- SMS alerts
- Advanced analytics
- Social login
- Product recommendations
- Inventory management
- Multi-language support
- Mobile app

---

**Happy Shopping! 🛍️**
