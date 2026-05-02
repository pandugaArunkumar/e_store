import os
from datetime import datetime
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename
from scripts.image_utils import validate_and_save_image
from models import db, User, Product, Cart, Order, Review, OrderItem, Category, Wishlist, ProductVariant, Payment
print(">>> THIS IS THE APP.PY BEING RUN <<<")
import stripe
app = Flask(__name__)

# Register a safe getattr helper for Jinja templates to avoid UndefinedError
def _jinja_getattr(obj, name, default=None):
    try:
        return getattr(obj, name, default)
    except Exception:
        return default

app.jinja_env.globals['getattr'] = _jinja_getattr

# Helper to resolve image paths for templates
def _image_url(path):
    try:
        # No path -> use default placeholder
        if not path:
            return url_for('static', filename='images/denim.avif')

        # Absolute URL or root-relative path -> return as-is
        if isinstance(path, str) and (path.startswith('http') or path.startswith('/')):
            return path

        # If the path already contains the images/ folder, return static url
        static_path = path
        if not path.startswith('images/'):
            # Prefer file inside static/images if it exists
            candidate = os.path.join(app.root_path, 'static', 'images', path)
            if os.path.exists(candidate):
                static_path = f'images/{path}'
            else:
                # Check if the file exists directly under static
                candidate2 = os.path.join(app.root_path, 'static', path)
                if os.path.exists(candidate2):
                    static_path = path
                else:
                    # As a last resort, try adding images/ prefix anyway
                    static_path = f'images/{path}'

        return url_for('static', filename=static_path)
    except Exception:
        return url_for('static', filename='images/denim.avif')

app.jinja_env.globals['image_url'] = _image_url


# Helper to format prices in Indian Rupees (₹) - Prices are already in INR
def _format_price_inr(price):
    """Format price in Indian Rupees with proper formatting"""
    if not price:
        return "₹0.00"
    # Prices are already in INR, just format with comma separation
    return f"₹{price:,.2f}"

app.jinja_env.globals['format_price_inr'] = _format_price_inr


# Build a cached list of available images in static/images for quick lookup
_IMAGE_FILES = []
images_dir_path = os.path.join(app.root_path, 'static', 'images')
if os.path.isdir(images_dir_path):
    try:
        for fn in os.listdir(images_dir_path):
            if fn.lower().endswith(('.avif', '.webp', '.jpg', '.jpeg', '.png', '.gif', '.svg')):
                _IMAGE_FILES.append(fn)
    except Exception:
        _IMAGE_FILES = []


def _choose_product_image(product):
    """Return a static URL for a representative image for the product.
    Priority:
      1. Use product.image if it exists and file is present
      2. Match keywords from product name or category against available image filenames
      3. Fallback to a small curated default set or `default.png`
    """
    try:
        # 1) product.image (full URL or static file)
        if product:
            img_field = (product.image or '').strip()
            if img_field:
                # Full URL or root-relative => return as-is via image_url helper
                if img_field.startswith('http') or img_field.startswith('/'):
                    return _image_url(img_field)

                # If path exists under static/ or static/images/
                candidate_path = os.path.join(app.root_path, 'static', img_field)
                candidate_path2 = os.path.join(app.root_path, 'static', 'images', img_field)
                if os.path.exists(candidate_path):
                    return _image_url(img_field)
                if os.path.exists(candidate_path2):
                    return _image_url(f'images/{img_field}')

        # 2) build robust tokens from product name + category
        name_tokens = []
        if product:
            name = (product.name or '')
            cat_name = getattr(product, 'category').name if getattr(product, 'category', None) else ''
            combined = f"{name} {cat_name}".lower()
            # replace non-alphanum with spaces, split, remove short tokens
            raw_tokens = [t for t in ''.join(ch if ch.isalnum() else ' ' for ch in combined).split() if len(t) > 2]

            # normalize simple plurals (naive): dresses -> dress
            def normalize(t):
                if t.endswith('ies'):
                    return t[:-3] + 'y'
                if t.endswith('s') and len(t) > 3:
                    return t[:-1]
                return t

            name_tokens = list({normalize(t) for t in raw_tokens})

        # Preferred keyword map -> prefer matching image filenames that commonly exist
        preferred_keywords = ['hoodie', 'denim', 'shirt', 'sweatshirt', 'winter', 'women', 'dress', 'jeans', 'shoe', 'women1', 'winter16']

        # 2a) Try strong keyword matches first (preferred order)
        for kw in preferred_keywords:
            for fn in _IMAGE_FILES:
                if kw in fn.lower():
                    return _image_url(f'images/{fn}')

        # 2b) Token-based matching (match any token as substring in filename)
        for token in name_tokens:
            for fn in _IMAGE_FILES:
                if token in fn.lower():
                    return _image_url(f'images/{fn}')

        # 2c) Fallback: look for any filename that contains a token prefix
        for token in name_tokens:
            for fn in _IMAGE_FILES:
                if fn.lower().startswith(token) or fn.lower().endswith(token + '.avif'):
                    return _image_url(f'images/{fn}')

        # 3) curated fallbacks - prefer hero or product-like images
        for fav in ['hero1.webp', 'hoodie.avif', 'denim.avif', 'women1.avif', 'winter16.avif', 'shirt.avif', 'default.png', 'denim.avif']:
            if fav in _IMAGE_FILES:
                return _image_url(f'images/{fav}')

        # final fallback
        return _image_url('images/denim.avif')
    except Exception:
        return _image_url('images/denim.avif')


app.jinja_env.globals['product_image'] = _choose_product_image


def _available_stock(product):
    """Return total available stock for a product, considering product.stock and variants."""
    try:
        if not product:
            return 0
        total = 0
        # product stock column
        try:
            if getattr(product, 'stock', None) is not None:
                total += int(product.stock or 0)
        except Exception:
            pass

        # sum variant stocks if present
        try:
            variants = getattr(product, 'variants', []) or []
            for v in variants:
                try:
                    total += int(getattr(v, 'stock', 0) or 0)
                except Exception:
                    continue
        except Exception:
            pass

        return total
    except Exception:
        return 0


app.jinja_env.globals['available_stock'] = _available_stock

# Context processor to make session available in all templates
@app.context_processor
def inject_session():
    return dict(session=session)

# Configure static folder
app.config['STATIC_FOLDER'] = os.path.join(os.getcwd(), 'static')
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB max file size
# Where uploaded product images will be stored
app.config['UPLOAD_FOLDER'] = os.path.join(app.root_path, 'static', 'images')

# =====================
# LOAD CONFIGURATION
# =====================
def load_db_config():
    """Load database configuration from config.ini"""
    config = {
        'MYSQL_HOST': 'localhost',
        'MYSQL_USER': 'root',
        'MYSQL_PASSWORD': '',
        'MYSQL_DATABASE': 'estore_db',
        'MYSQL_PORT': 3306,
        'STRIPE_PUBLIC_KEY': 'pk_test_51234567890',  # Replace with your Stripe public key
        'STRIPE_SECRET_KEY': 'sk_test_1234567890',   # Replace with your Stripe secret key
        'ADMIN_EMAIL': 'aky9010@gmail.com',
        'ADMIN_PASSWORD': '12345'
    }
    
    # Try multiple paths for config.ini
    config_paths = [
        'config.ini',
        os.path.join(os.path.dirname(__file__), 'config.ini'),
        os.path.join(os.getcwd(), 'config.ini'),
        os.path.join(os.path.dirname(os.path.abspath(__file__)), 'config.ini')
    ]
    
    config_file = None
    for path in config_paths:
        if os.path.exists(path):
            config_file = path
            print(f"DEBUG: Found config.ini at: {path}")
            break
    
    if config_file:
        try:
            with open(config_file, 'r') as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith('#'):
                        if '=' in line:
                            key, value = line.split('=', 1)
                            key = key.strip().upper()
                            value = value.strip().strip("'\"")
                            if key in config:
                                config[key] = value
                                print(f"DEBUG: Loaded {key} = {value}")
        except Exception as e:
            print(f"DEBUG: Error loading config.ini: {e}")
    else:
        print(f"DEBUG: config.ini not found in any path, using defaults")
    
    return config

db_config = load_db_config()

# Initialize Stripe
stripe.api_key = db_config.get('STRIPE_SECRET_KEY', 'sk_test_1234567890')

# =====================
# APP CONFIG
# =====================
# Allow overriding DB via environment variable or config.ini (DB_URI) for local dev
db_uri = os.environ.get('DATABASE_URL') or db_config.get('DB_URI')
if not db_uri:
    # MySQL Configuration from config.ini
    if db_config['MYSQL_PASSWORD']:
        db_uri = f"mysql+pymysql://{db_config['MYSQL_USER']}:{db_config['MYSQL_PASSWORD']}@{db_config['MYSQL_HOST']}:{db_config['MYSQL_PORT']}/{db_config['MYSQL_DATABASE']}"
    else:
        db_uri = f"mysql+pymysql://{db_config['MYSQL_USER']}@{db_config['MYSQL_HOST']}:{db_config['MYSQL_PORT']}/{db_config['MYSQL_DATABASE']}"

app.config['SQLALCHEMY_DATABASE_URI'] = db_uri
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SECRET_KEY'] = 'your-secret-key-here-change-in-production'

# Stripe Keys for Jinja2 templates
app.config['STRIPE_PUBLIC_KEY'] = db_config.get('STRIPE_PUBLIC_KEY', 'pk_test_1234567890')

db.init_app(app)

# =====================
# LOGIN MANAGER
# =====================
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'


@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))


# =====================
# DECORATORS
# =====================
def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        # Allow admin access if session flag is set (fixed-credentials login)
        if session.get('is_admin'):
            return f(*args, **kwargs)

        # Otherwise allow if logged-in user has admin role
        if current_user.is_authenticated and getattr(current_user, 'role', None) == 'admin':
            return f(*args, **kwargs)

        flash('Admin access required', 'danger')
        return redirect('/products')
    return decorated_function


# =====================
# HOME
# =====================
@app.route('/')
def home():
    # Exclude specific categories from display
    excluded_categories = ['fragrance', 'jewellery', 'innerwear', 'belts']
    categories = [cat for cat in Category.query.all() 
                  if not any(excluded.lower() in cat.name.lower() for excluded in excluded_categories)]
    
    featured_products = Product.query.limit(8).all()

    # Premium carousel slides with images from sliderpics folder
    carousel_slides = [
        {
            'image': url_for('static', filename='sliderpics/elegent.jpg'),
            'product_name': 'Premium Dress Collection',
            'title': 'Elegant Dresses',
            'subtitle': 'Discover our exquisite collection of premium dresses crafted from the finest fabrics. From casual to formal wear, each dress is designed to make you shine.',
            'category': 'dresses',
            'link': url_for('products') + '?search=dress',
            'link_text': 'Shop Dresses',
            'price': '₹1,200 - ₹3,000',
            'color': '#2c3e50'
        },
        {
            'image': url_for('static', filename='sliderpics/jeans.jpg'),
            'product_name': 'Premium Jeans Collection',
            'title': 'Premium Jeans',
            'subtitle': 'Experience comfort and style with our curated selection of premium denim. From classic blue to contemporary washes, find your perfect fit.',
            'category': 'jeans',
            'link': url_for('products') + '?search=jeans',
            'link_text': 'Shop Jeans',
            'price': '₹1,500 - ₹2,800',
            'color': '#1a202c'
        },
        {
            'image': url_for('static', filename='sliderpics/accessories.jpg'),
            'product_name': 'Premium Accessories Collection',
            'title': 'Stylish Accessories',
            'subtitle': 'Complete your look with our sophisticated range of accessories and shoes. From statement bags to elegant shoes, elevate every outfit.',
            'category': 'accessories',
            'link': url_for('products') + '?search=accessory',
            'link_text': 'Shop Accessories',
            'price': '₹800 - ₹2,500',
            'color': '#8b5a2b'
        }
    ]

    return render_template('home.html', categories=categories, featured_products=featured_products, carousel_slides=carousel_slides)


# =====================
# BLOG PAGE
# =====================
@app.route('/blog')
def blog():
    # Example static blog data (you can later fetch from DB)
    posts = [
        {
            "title": "Fashion Trends 2026",
            "date": "Feb 24, 2026",
            "content": "Discover the latest fashion trends for this season..."
        },
        {
            "title": "How to Style Winter Outfits",
            "date": "Feb 20, 2026",
            "content": "Tips and tricks for creating perfect winter looks..."
        },
        {
            "title": "Top Summer Collection",
            "date": "Feb 10, 2026",
            "content": "Explore the best summer styles and collections..."
        }
    ]

    return render_template('blog.html', posts=posts)


# =====================
# CONTACT PAGE
# =====================
@app.route('/contact', methods=['GET', 'POST'])
def contact():
    if request.method == 'POST':
        name = request.form.get('name')
        email = request.form.get('email')
        message = request.form.get('message')

        # Debug (check terminal)
        print(f"Name: {name}, Email: {email}, Message: {message}")

        # You can save to DB here later

        flash('✅ Thank you! Your message has been sent.', 'success')
        return redirect(url_for('contact'))

    return render_template('contact.html')
# =====================
# REGISTER
# =====================
@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        if User.query.filter_by(email=request.form['email']).first():
            flash('Email already registered', 'danger')
            return redirect('/login')

        user = User(
            name=request.form['name'],
            email=request.form['email'],
            password=generate_password_hash(request.form['password']),
            phone=request.form.get('phone', ''),
            city=request.form.get('city', '')
        )

        db.session.add(user)
        db.session.commit()

        flash('Registration successful! Please login.', 'success')
        return redirect('/login')

    return render_template('register.html')


# =====================
# LOGIN
# =====================
@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = (request.form.get('email') or '').strip()
        password = request.form.get('password') or ''
        
        # First: Check fixed admin credentials from config
        admin_email = db_config.get('ADMIN_EMAIL', 'aky9010@gmail.com')
        admin_password = db_config.get('ADMIN_PASSWORD', '123456')
        
        if email == admin_email and password == admin_password:
            # Admin login via config credentials
            session.pop('is_admin', None)  # Clear first
            session['is_admin'] = True
            flash('✅ Admin logged in', 'success')
            return redirect('/admin')
        
        # Second: Check database for user
        user = User.query.filter_by(email=email).first()
        
        if user and check_password_hash(user.password, password):
            # Clear admin session flag for regular users
            session.pop('is_admin', None)
            logout_user()  # Clear any previous user
            login_user(user)
            
            # If user has admin role, go to admin dashboard
            if getattr(user, 'role', None) == 'admin':
                session['is_admin'] = True
                flash('✅ Admin logged in', 'success')
                return redirect('/admin')
            else:
                # Regular user goes to products
                flash('✅ Logged in successfully', 'success')
                next_page = request.args.get('next')
                return redirect(next_page) if next_page else redirect('/products')
        
        flash('❌ Invalid email or password', 'danger')
    
    return render_template('login.html')


# =====================
# LOGOUT
# =====================
@app.route('/logout')
def logout():
    # Clear admin session flag
    session.pop('is_admin', None)
    logout_user()
    flash('✅ Logged out successfully', 'success')
    return redirect('/')


# =====================
# PRODUCTS WITH BETTER FILTERING
# =====================
@app.route('/products')
def products():
    page = request.args.get('page', 1, type=int)
    search = request.args.get('search', '').strip()
    category_id = request.args.get('category', type=int)
    gender = request.args.get('gender', '').strip()
    season = request.args.get('season', '').strip()
    min_price = request.args.get('min_price', type=float)
    max_price = request.args.get('max_price', type=float)
    sort = request.args.get('sort', 'newest')

    query = Product.query

    # 🔍 Search
    if search:
        query = query.filter(Product.name.ilike(f"%{search}%"))

    # 📂 Category
    if category_id:
        query = query.filter(Product.category_id == category_id)

    # 👥 Gender
    if gender:
        query = query.filter(Product.gender == gender)

    # ❄️ Season
    if season:
        query = query.filter(Product.season == season)

    # 💰 Price Range
    if min_price is not None:
        query = query.filter(Product.price >= min_price)
    if max_price is not None:
        query = query.filter(Product.price <= max_price)

    # ↕️ Sorting
    if sort == 'price_low':
        query = query.order_by(Product.price.asc())
    elif sort == 'price_high':
        query = query.order_by(Product.price.desc())
    elif sort == 'rating':
        query = query.order_by(Product.rating.desc())
    else:
        query = query.order_by(Product.created_at.desc())

    products = query.paginate(page=page, per_page=12, error_out=False)
    categories = Category.query.all()

    return render_template(
        'products.html',
        products=products,
        categories=categories,
        current_category=category_id,
        current_gender=gender,
        current_season=season,
        current_search=search
    )


# =====================
# CATEGORY VIEW
# =====================
@app.route('/category/<int:category_id>')
def category_view(category_id):
    category = Category.query.get_or_404(category_id)
    page = request.args.get('page', 1, type=int)
    
    products = Product.query.filter_by(category_id=category_id).paginate(page=page, per_page=12, error_out=False)
    categories = Category.query.all()
    
    return render_template(
        'products.html',
        products=products,
        categories=categories,
        selected_category=category,
        current_category=category_id
    )


# =====================
# ADD TO CART
# =====================
@app.route('/add-to-cart/<int:product_id>', methods=['POST'])
@login_required
def add_to_cart(product_id):
    product = Product.query.get_or_404(product_id)
    size = request.form.get('size', '')
    color = request.form.get('color', '')
    quantity = int(request.form.get('quantity', 1))

    if product.stock < quantity:
        flash('Insufficient stock', 'warning')
        return redirect(url_for('product_detail', id=product_id))

    cart_item = Cart.query.filter_by(
        user_id=current_user.id,
        product_id=product.id,
        size=size,
        color=color
    ).first()

    if cart_item:
        cart_item.quantity += quantity
    else:
        cart_item = Cart(
            user_id=current_user.id,
            product_id=product.id,
            quantity=quantity,
            size=size,
            color=color
        )
        db.session.add(cart_item)

    db.session.commit()
    flash('✅ Added to cart', 'success')
    return redirect(url_for('cart'))


# =====================
# BUY NOW
# =====================
@app.route('/buy-now/<int:product_id>', methods=['POST'])
@login_required
def buy_now(product_id):
    product = Product.query.get_or_404(product_id)
    size = request.form.get('size', '')
    color = request.form.get('color', '')
    quantity = int(request.form.get('quantity', 1))

    if product.stock < quantity:
        flash('Insufficient stock', 'warning')
        return redirect(url_for('product_detail', id=product_id))

    cart_item = Cart.query.filter_by(
        user_id=current_user.id,
        product_id=product.id,
        size=size,
        color=color
    ).first()

    if cart_item:
        cart_item.quantity += quantity
    else:
        cart_item = Cart(
            user_id=current_user.id,
            product_id=product.id,
            quantity=quantity,
            size=size,
            color=color
        )
        db.session.add(cart_item)

    db.session.commit()
    return redirect(url_for('cart'))


# =====================
# CART
# =====================
@app.route('/cart')
@login_required
def cart():
    items = Cart.query.filter_by(user_id=current_user.id).all()
    subtotal = sum((item.product.discount_price or item.product.price) * item.quantity for item in items)
    tax = 0  # No tax calculation for now
    total = subtotal + tax

    return render_template('cart.html', cart=items, subtotal=subtotal, tax=tax, total=total)


# =====================
# REMOVE FROM CART
# =====================
@app.route('/remove-from-cart/<int:cart_id>')
@login_required
def remove_from_cart(cart_id):
    item = Cart.query.get_or_404(cart_id)

    if item.user_id != current_user.id:
        flash('Unauthorized action', 'danger')
        return redirect('/cart')

    db.session.delete(item)
    db.session.commit()

    flash('Item removed from cart', 'success')
    return redirect('/cart')


# =====================
# UPDATE CART QUANTITY
# =====================
@app.route('/update-cart/<int:cart_id>', methods=['POST'])
@login_required
def update_cart(cart_id):
    item = Cart.query.get_or_404(cart_id)

    if item.user_id != current_user.id:
        return jsonify({'error': 'Unauthorized'}), 403

    quantity = int(request.form.get('quantity', 1))
    if quantity <= 0:
        db.session.delete(item)
    else:
        item.quantity = quantity

    db.session.commit()
    flash('Cart updated', 'success')
    return redirect('/cart')


# =====================
# WISHLIST
# =====================
@app.route('/wishlist')
@login_required
def wishlist():
    items = Wishlist.query.filter_by(user_id=current_user.id).all()
    return render_template('wishlist.html', wishlist_items=items)


@app.route('/add-to-wishlist/<int:product_id>')
@login_required
def add_to_wishlist(product_id):
    product = Product.query.get_or_404(product_id)
    
    existing = Wishlist.query.filter_by(
        user_id=current_user.id,
        product_id=product_id
    ).first()

    if existing:
        flash('Already in wishlist', 'info')
    else:
        wishlist_item = Wishlist(
            user_id=current_user.id,
            product_id=product_id
        )
        db.session.add(wishlist_item)
        db.session.commit()
        flash('✅ Added to wishlist', 'success')

    return redirect(url_for('product_detail', id=product_id))


@app.route('/remove-from-wishlist/<int:wishlist_id>')
@login_required
def remove_from_wishlist(wishlist_id):
    item = Wishlist.query.get_or_404(wishlist_id)

    if item.user_id != current_user.id:
        flash('Unauthorized', 'danger')
        return redirect('/wishlist')

    db.session.delete(item)
    db.session.commit()
    flash('Removed from wishlist', 'success')
    return redirect('/wishlist')


# =====================
# PRODUCT DETAIL
# =====================
@app.route('/product/<int:id>')
def product_detail(id):
    product = Product.query.get_or_404(id)
    reviews = Review.query.filter_by(product_id=id).all()
    variants = ProductVariant.query.filter_by(product_id=id).all()
    
    in_wishlist = False
    if current_user.is_authenticated:
        in_wishlist = Wishlist.query.filter_by(
            user_id=current_user.id,
            product_id=id
        ).first() is not None

    # Related products from same category
    related_products = Product.query.filter(
        Product.category_id == product.category_id,
        Product.id != product.id
    ).limit(6).all()

    return render_template(
        'product_detail.html',
        product=product,
        reviews=reviews,
        variants=variants,
        related_products=related_products,
        in_wishlist=in_wishlist
    )


# =====================
# ADD REVIEW
# =====================
@app.route('/add-review/<int:product_id>', methods=['POST'])
@login_required
def add_review(product_id):
    product = Product.query.get_or_404(product_id)
    
    rating = int(request.form.get('rating', 5))
    comment = request.form.get('comment', '')

    # Check if user already reviewed this product
    existing_review = Review.query.filter_by(
        product_id=product_id,
        user_id=current_user.id
    ).first()

    if existing_review:
        existing_review.rating = rating
        existing_review.comment = comment
        existing_review.updated_at = datetime.utcnow()
        flash('Review updated', 'success')
    else:
        review = Review(
            rating=rating,
            comment=comment,
            product_id=product_id,
            user_id=current_user.id,
            verified_purchase=True
        )
        db.session.add(review)
        flash('✅ Review added', 'success')

    # Update product rating
    product.rating_count = Review.query.filter_by(product_id=product_id).count()
    avg_rating = db.session.query(db.func.avg(Review.rating)).filter_by(product_id=product_id).scalar()
    product.rating = float(avg_rating) if avg_rating else 0

    db.session.commit()
    return redirect(url_for('product_detail', id=product_id))


# =====================
# PROFILE
# =====================
@app.route('/profile')
@login_required
def profile():
    return render_template('profile.html', user=current_user)


@app.route('/edit-profile', methods=['GET', 'POST'])
@login_required
def edit_profile():
    if request.method == 'POST':
        current_user.name = request.form.get('name', current_user.name)
        current_user.phone = request.form.get('phone', current_user.phone)
        current_user.city = request.form.get('city', current_user.city)

        db.session.commit()
        flash('Profile updated successfully', 'success')
        return redirect('/profile')
    
    return render_template('edit_profile.html')


@app.route('/update-profile', methods=['POST'])
@login_required
def update_profile():
    current_user.name = request.form.get('name', current_user.name)
    current_user.phone = request.form.get('phone', current_user.phone)
    current_user.address = request.form.get('address', current_user.address)
    current_user.city = request.form.get('city', current_user.city)

    db.session.commit()
    flash('Profile updated successfully', 'success')
    return redirect('/profile')


# =====================
# ADDRESS MANAGEMENT
# =====================
@app.route('/add-address', methods=['POST'])
@login_required
def add_address():
    from models import Address
    
    try:
        label = request.form.get('label', 'Home')
        address = request.form.get('address')
        city = request.form.get('city')
        state = request.form.get('state')
        pincode = request.form.get('pincode')
        phone = request.form.get('phone')
        is_default = request.form.get('is_default') == 'on'
        
        if not all([address, city, pincode, phone]):
            flash('Please fill all required fields', 'error')
            return redirect('/profile#addresses')
        
        # If this is the default, unset other defaults
        if is_default:
            Address.query.filter_by(user_id=current_user.id, is_default=True).update({'is_default': False})
        
        new_address = Address(
            user_id=current_user.id,
            label=label,
            address=address,
            city=city,
            state=state,
            pincode=pincode,
            phone=phone,
            is_default=is_default
        )
        
        db.session.add(new_address)
        db.session.commit()
        flash('Address added successfully', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error adding address: {str(e)}', 'error')
    
    return redirect('/profile#addresses')


@app.route('/edit-address/<int:address_id>', methods=['POST'])
@login_required
def edit_address(address_id):
    from models import Address
    
    try:
        address = Address.query.get_or_404(address_id)
        
        # Check if user owns this address
        if address.user_id != current_user.id:
            flash('Unauthorized', 'error')
            return redirect('/profile#addresses')
        
        address.label = request.form.get('label', address.label)
        address.address = request.form.get('address', address.address)
        address.city = request.form.get('city', address.city)
        address.state = request.form.get('state', address.state)
        address.pincode = request.form.get('pincode', address.pincode)
        address.phone = request.form.get('phone', address.phone)
        is_default = request.form.get('is_default') == 'on'
        
        # If setting as default, unset other defaults
        if is_default and not address.is_default:
            Address.query.filter_by(user_id=current_user.id, is_default=True).update({'is_default': False})
        
        address.is_default = is_default
        db.session.commit()
        flash('Address updated successfully', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error updating address: {str(e)}', 'error')
    
    return redirect('/profile#addresses')


@app.route('/delete-address/<int:address_id>', methods=['POST'])
@login_required
def delete_address(address_id):
    from models import Address
    
    try:
        address = Address.query.get_or_404(address_id)
        
        # Check if user owns this address
        if address.user_id != current_user.id:
            flash('Unauthorized', 'error')
            return redirect('/profile#addresses')
        
        db.session.delete(address)
        db.session.commit()
        flash('Address deleted successfully', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error deleting address: {str(e)}', 'error')
    
    return redirect('/profile#addresses')


@app.route('/set-default-address/<int:address_id>', methods=['POST'])
@login_required
def set_default_address(address_id):
    from models import Address
    
    try:
        address = Address.query.get_or_404(address_id)
        
        # Check if user owns this address
        if address.user_id != current_user.id:
            flash('Unauthorized', 'error')
            return redirect('/profile#addresses')
        
        # Unset all other defaults
        Address.query.filter_by(user_id=current_user.id, is_default=True).update({'is_default': False})
        address.is_default = True
        db.session.commit()
        flash('Default address updated', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error setting default address: {str(e)}', 'error')
    
    return redirect('/profile#addresses')


# =====================
# ORDERS
# =====================
@app.route('/orders')
@login_required
def orders():
    page = request.args.get('page', 1, type=int)

    pagination = Order.query.filter_by(user_id=current_user.id)\
        .order_by(Order.created_at.desc())\
        .paginate(page=page, per_page=10)

    return render_template(
        'orders.html',
        orders=pagination.items,   # ✅ actual list
        pagination=pagination      # ✅ pagination object
    )


# =====================
# =====================
# CHECKOUT WITH PAYMENT
# =====================
@app.route('/checkout', methods=['GET', 'POST'])
@login_required
def checkout():
    """Checkout page with payment gateway"""
    cart_items = Cart.query.filter_by(user_id=current_user.id).all()
    
    if not cart_items:
        flash('Your cart is empty', 'danger')
        return redirect('/cart')
    
    total = sum((item.product.discount_price or item.product.price) * item.quantity for item in cart_items)
    
    if request.method == 'POST':
        address = request.form.get('address')
        city = request.form.get('city')
        pincode = request.form.get('pincode')
        phone = request.form.get('phone')
        
        if not all([address, city, pincode, phone]):
            flash('Please fill all delivery details', 'danger')
            return redirect('/checkout')
        
        # Create order (status: pending payment)
        order = Order(
            user_id=current_user.id,
            total_amount=total,
            status='Pending',
            delivery_address=address,
            delivery_city=city,
            delivery_pincode=pincode,
            delivery_phone=phone
        )
        db.session.add(order)
        db.session.flush()
        
        # Add order items
        for item in cart_items:
            order_item = OrderItem(
                order_id=order.id,
                product_id=item.product.id,
                quantity=item.quantity,
                price=item.product.discount_price or item.product.price,
                size=item.size,
                color=item.color
            )
            db.session.add(order_item)
        
        db.session.commit()
        
        # Redirect to payment page
        return redirect(url_for('payment', order_id=order.id))
    
    return render_template('checkout.html', 
                          cart_items=cart_items, 
                          total=total,
                          stripe_public_key=app.config['STRIPE_PUBLIC_KEY'])


# =====================
# PAYMENT GATEWAY
# =====================
@app.route('/payment/<int:order_id>', methods=['GET', 'POST'])
@login_required
def payment(order_id):
    """Process payment with Stripe"""
    order = Order.query.get_or_404(order_id)
    
    if order.user_id != current_user.id:
        flash('Unauthorized', 'danger')
        return redirect('/orders')
    
    if request.method == 'POST':
        try:
            token = request.form.get('stripeToken')
            
            # Check if using test/dummy Stripe keys or demo token
            secret_key = app.config.get('STRIPE_SECRET_KEY', '')
            is_demo_mode = (secret_key.startswith('sk_test_123') or not secret_key.startswith('sk_') or token.startswith('tok_demo_'))
            
            if is_demo_mode:
                # Use mock payment for testing with fake keys or demo tokens
                charge = type('obj', (object,), {
                    'id': f'ch_test_{order.id}_mock'
                })()
            else:
                # Create Stripe charge with real keys
                charge = stripe.Charge.create(
                    amount=int(order.total_amount * 100),  # Amount in paise (INR subunit)
                    currency='inr',
                    source=token,
                    description=f'Order #{order.id} - {current_user.email}'
                )
            
            # Record payment
            payment = Payment(
                order_id=order.id,
                user_id=current_user.id,
                stripe_payment_id=charge.id,
                amount=order.total_amount,
                status='success',
                payment_method='card'
            )
            db.session.add(payment)
            
            # Update order status
            order.status = 'Processing'
            
            # Decrease product stock
            for item in order.items:
                item.product.stock -= item.quantity
            
            # Clear cart
            Cart.query.filter_by(user_id=current_user.id).delete()
            
            db.session.commit()
            
            flash('🎉 Payment successful! Your order is confirmed.', 'success')
            return redirect(url_for('order_success', order_id=order.id))
            
        except stripe.error.CardError as e:
            payment = Payment(
                order_id=order.id,
                user_id=current_user.id,
                amount=order.total_amount,
                status='failed',
                payment_method='card'
            )
            db.session.add(payment)
            db.session.commit()
            flash(f'❌ Card declined: {e.user_message}', 'danger')
            return redirect(url_for('payment', order_id=order.id))
        except Exception as e:
            flash(f'❌ Payment error: {str(e)}', 'danger')
            return redirect(url_for('payment', order_id=order.id))
    
    return render_template('payment.html', 
                          order=order,
                          stripe_public_key=app.config['STRIPE_PUBLIC_KEY'])


# =====================
# ORDER SUCCESS
# =====================
@app.route('/order-success/<int:order_id>')
@login_required
def order_success(order_id):
    """Order confirmation page"""
    order = Order.query.get_or_404(order_id)
    
    if order.user_id != current_user.id:
        flash('Unauthorized', 'danger')
        return redirect('/orders')
    
    return render_template('order_success.html', order=order)


# track order page (basic implementation)

@app.route('/track_order/<int:order_id>')
@login_required
def track_order(order_id):
    order = Order.query.get_or_404(order_id)

    if order.user_id != current_user.id:
        flash('Unauthorized access', 'danger')
        return redirect(url_for('orders'))

    return render_template('track_order.html', order=order)


# =====================
# PLACE ORDER (Legacy - Direct without payment)
# =====================
@app.route('/place-order', methods=['POST'])
@login_required
def place_order():
    """Legacy order placement - now redirects to checkout"""
    return redirect(url_for('checkout'))
    return redirect(url_for('track_order', order_id=order.id))


@app.route('/buy-again/<int:order_id>')
@login_required

def buy_again(order_id):
    order = Order.query.get_or_404(order_id)

    if order.user_id != current_user.id:
        flash('Unauthorized access', 'danger')
        return redirect(url_for('orders'))

    for item in order.items:
        cart_item = Cart.query.filter_by(
            user_id=current_user.id,
            product_id=item.product_id,
            size=item.size,
            color=item.color
        ).first()

        if cart_item:
            cart_item.quantity += item.quantity
        else:
            db.session.add(Cart(
                user_id=current_user.id,
                product_id=item.product_id,
                quantity=item.quantity,
                size=item.size,
                color=item.color
            ))

    db.session.commit()
    flash('Items added to cart!', 'success')
    return redirect(url_for('cart'))


# =====================
# ADMIN DASHBOARD
# =====================
@app.route('/admin/login', methods=['GET', 'POST'])
def admin_login():
    # Redirect to unified login page
    return redirect('/login')


@app.route('/admin/logout')
def admin_logout():
    # clear session admin flag if present
    session.pop('is_admin', None)
    logout_user()
    flash('✅ Logged out successfully', 'success')
    return redirect('/')

@app.route('/admin')
@admin_required
def admin_dashboard():
    total_products = Product.query.count()
    total_orders = Order.query.count()
    total_users = User.query.count()
    total_revenue = db.session.query(db.func.sum(Order.total_amount)).scalar() or 0
    
    # Enhanced statistics
    low_stock_count = Product.query.filter(Product.stock < 10).count()
    in_stock_count = Product.query.filter(Product.stock > 0).count()
    avg_price = db.session.query(db.func.avg(Product.price)).scalar() or 0
    low_stock_products = Product.query.filter(Product.stock < 10).limit(5).all()
    products = Product.query.all()

    return render_template(
        'admin/dashboard.html',
        products=products,
        total_products=total_products,
        total_orders=total_orders,
        total_users=total_users,
        total_revenue=total_revenue,
        low_stock_count=low_stock_count,
        in_stock_count=in_stock_count,
        avg_price=avg_price,
        low_stock_products=low_stock_products
    )


# =====================
# ADMIN - PRODUCTS LIST
# =====================
@app.route('/admin/products')
@admin_required
def admin_products():
    search = request.args.get('search', '').strip()
    category_id = request.args.get('category', '').strip()
    stock_status = request.args.get('stock_status', '').strip()
    
    query = Product.query
    
    # Apply filters
    if search:
        query = query.filter(Product.name.ilike(f'%{search}%'))
    
    if category_id:
        try:
            query = query.filter(Product.category_id == int(category_id))
        except:
            pass
    
    if stock_status == 'in_stock':
        query = query.filter(Product.stock > 0)
    elif stock_status == 'low_stock':
        query = query.filter(Product.stock.between(1, 9))
    elif stock_status == 'out_of_stock':
        query = query.filter(Product.stock == 0)
    
    products = query.order_by(Product.created_at.desc()).all()
    categories = Category.query.all()
    low_stock_count = Product.query.filter(Product.stock < 10).count()
    
    return render_template(
        'admin/products.html',
        products=products,
        categories=categories,
        low_stock_count=low_stock_count
    )


# =====================
# ADMIN - EDIT PRODUCT
# =====================
@app.route('/admin/edit-product/<int:id>', methods=['GET', 'POST'])
@admin_required
def edit_product(id):
    product = Product.query.get_or_404(id)
    categories = Category.query.all()

    if request.method == 'POST':
        try:
            # Parse form data with validation
            name = request.form.get('name', '').strip()
            price_str = request.form.get('price', '').strip()
            discount_price_str = request.form.get('discount_price', '').strip()
            category_id_str = request.form.get('category_id', '').strip()
            stock_str = request.form.get('stock', '0').strip()
            
            if not name or not price_str or not category_id_str:
                flash('❌ Name, Price, and Category are required', 'danger')
                return render_template('admin/edit_product.html', product=product, categories=categories)
            
            product.name = name
            product.price = float(price_str)
            product.discount_price = float(discount_price_str) if discount_price_str else None
            product.category_id = int(category_id_str)
            product.gender = request.form.get('gender', '')
            product.season = request.form.get('season', '')
            product.description = request.form.get('description', '')
            
            # Keep existing image unless a new filename or file is provided
            form_image = request.form.get('image', '')
            if form_image:
                product.image = form_image

            # Handle uploaded image file (optional) - overrides form image
            image_file = request.files.get('image_file')
            if image_file and image_file.filename:
                filename = secure_filename(image_file.filename)
                saved, thumb = validate_and_save_image(image_file, app.config['UPLOAD_FOLDER'], filename)
                if saved:
                    product.image = saved
            product.stock = int(stock_str) if stock_str else 0

            # --- Variant handling ---
            # Delete selected variants
            try:
                delete_ids = request.form.getlist('delete_variant_ids') or []
                for vid in delete_ids:
                    try:
                        v = ProductVariant.query.get(int(vid))
                        if v and v.product_id == product.id:
                            db.session.delete(v)
                    except Exception:
                        continue
            except Exception:
                pass

            # Add new variants if provided
            try:
                sizes = request.form.getlist('variant_size[]') or request.form.getlist('variant_size') or []
                colors = request.form.getlist('variant_color[]') or request.form.getlist('variant_color') or []
                stocks = request.form.getlist('variant_stock[]') or request.form.getlist('variant_stock') or []
                for i in range(len(sizes)):
                    size = (sizes[i] or '').strip()
                    color = (colors[i] or '').strip() if i < len(colors) else ''
                    try:
                        stock = int(stocks[i]) if i < len(stocks) and stocks[i] != '' else 0
                    except Exception:
                        stock = 0
                    if size or color:
                        sku = f"{product.id}-{size or 'STD'}-{color or 'DEF'}-{int(datetime.utcnow().timestamp())}"
                        variant = ProductVariant(product_id=product.id, size=size, color=color, stock=stock, sku=sku)
                        db.session.add(variant)
            except Exception:
                pass

            db.session.commit()
            flash('✅ Product updated successfully', 'success')
            return redirect('/admin')
        except ValueError as e:
            flash(f'❌ Invalid input: {str(e)}', 'danger')
            return render_template('admin/edit_product.html', product=product, categories=categories)
        except Exception as e:
            db.session.rollback()
            flash(f'❌ Error updating product: {str(e)}', 'danger')
            return render_template('admin/edit_product.html', product=product, categories=categories)

    return render_template('admin/edit_product.html', product=product, categories=categories)


# =====================
# ADMIN - ADD PRODUCT
# =====================
@app.route('/admin/add-product', methods=['GET', 'POST'])
@admin_required
def add_product():
    categories = Category.query.all()

    if request.method == 'POST':
        try:
            # Parse form data with validation
            name = request.form.get('name', '').strip()
            price_str = request.form.get('price', '').strip()
            discount_price_str = request.form.get('discount_price', '').strip()
            category_id_str = request.form.get('category_id', '').strip()
            stock_str = request.form.get('stock', '0').strip()
            
            if not name or not price_str or not category_id_str:
                flash('❌ Name, Price, and Category are required', 'danger')
                return render_template('admin/add_product.html', categories=categories)
            
            price = float(price_str)
            discount_price = float(discount_price_str) if discount_price_str else None
            category_id = int(category_id_str)
            stock = int(stock_str) if stock_str else 0
            
            product = Product(
                name=name,
                price=price,
                discount_price=discount_price,
                category_id=category_id,
                gender=request.form.get('gender', ''),
                season=request.form.get('season', ''),
                description=request.form.get('description', ''),
                image=request.form.get('image', ''),
                stock=stock
            )
            db.session.add(product)

            # Handle uploaded image file (optional)
            image_file = request.files.get('image_file')
            if image_file and image_file.filename:
                filename = secure_filename(image_file.filename)
                saved, thumb = validate_and_save_image(image_file, app.config['UPLOAD_FOLDER'], filename)
                if saved:
                    product.image = saved
            db.session.commit()
            flash('✅ Product added successfully', 'success')
            return redirect('/admin')
        except ValueError as e:
            flash(f'❌ Invalid input: {str(e)}', 'danger')
            return render_template('admin/add_product.html', categories=categories)
        except Exception as e:
            db.session.rollback()
            flash(f'❌ Error adding product: {str(e)}', 'danger')
            return render_template('admin/add_product.html', categories=categories)

    return render_template('admin/add_product.html', categories=categories)


# =====================
# ADMIN - DELETE PRODUCT
# =====================
@app.route('/admin/delete-product/<int:id>')
@admin_required
def delete_product(id):
    product = Product.query.get_or_404(id)
    db.session.delete(product)
    db.session.commit()
    flash('✅ Product deleted successfully', 'success')
    return redirect('/admin')


# =====================
# ADMIN - USER MANAGEMENT
# =====================
@app.route('/admin/users')
@admin_required
def admin_users():
    users = User.query.order_by(User.created_at.desc()).all()
    return render_template('admin/users.html', users=users)


@app.route('/admin/add-user', methods=['GET', 'POST'])
@admin_required
def admin_add_user():
    if request.method == 'POST':
        email = (request.form.get('email') or '').strip()
        if User.query.filter_by(email=email).first():
            flash('Email already exists', 'danger')
            return redirect(url_for('admin_add_user'))

        user = User(
            name=request.form.get('name', ''),
            email=email,
            password=generate_password_hash(request.form.get('password', '')),
            role=request.form.get('role', 'user')
        )
        db.session.add(user)
        db.session.commit()
        flash('✅ User added successfully', 'success')
        return redirect(url_for('admin_users'))

    return render_template('admin/add_user.html')


@app.route('/admin/edit-user/<int:id>', methods=['GET', 'POST'])
@admin_required
def admin_edit_user(id):
    user = User.query.get_or_404(id)
    if request.method == 'POST':
        user.name = request.form.get('name', user.name)
        user.email = (request.form.get('email') or user.email).strip()
        new_pw = request.form.get('password')
        if new_pw:
            user.password = generate_password_hash(new_pw)
        user.role = request.form.get('role', user.role)
        db.session.commit()
        flash('✅ User updated successfully', 'success')
        return redirect(url_for('admin_users'))

    return render_template('admin/edit_user.html', user=user)


@app.route('/admin/delete-user/<int:id>')
@admin_required
def admin_delete_user(id):
    user = User.query.get_or_404(id)
    db.session.delete(user)
    db.session.commit()
    flash('✅ User deleted successfully', 'success')
    return redirect(url_for('admin_users'))


# =====================
# ADMIN - ORDERS MANAGEMENT
# =====================
@app.route('/admin/orders', methods=['GET', 'POST'])
@admin_required
def admin_orders():
    if request.method == 'POST':
        order_id = request.form.get('order_id')
        action = request.form.get('action')
        
        order = Order.query.get_or_404(order_id)
        
        try:
            if action == 'accept':
                order.status = 'Processing'
                flash(f'✅ Order #{order_id} accepted and set to Processing', 'success')
            elif action == 'deny':
                order.status = 'Cancelled'
                flash(f'❌ Order #{order_id} denied', 'warning')
            
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            flash(f'Error updating order: {str(e)}', 'danger')
        
        return redirect(url_for('admin_orders'))
    
    # Get all orders sorted by date (newest first)
    recent_orders = Order.query.order_by(Order.created_at.desc()).all()
    
    return render_template('admin/orders.html', recent_orders=recent_orders)


# =====================
# ADMIN - VIEW ORDER DETAILS
# =====================
@app.route('/admin/order/<int:order_id>')
@admin_required
def admin_order_details(order_id):
    """Admin view for order details"""
    order = Order.query.get_or_404(order_id)
    
    return render_template('track_order.html', order=order)


# =====================
# ERROR HANDLERS
# =====================
@app.errorhandler(404)
def not_found(error):
    return render_template('404.html'), 404


@app.errorhandler(500)
def server_error(error):
    return render_template('500.html'), 500


# =====================
# RUN APP
# =====================
if __name__ == "__main__":
    with app.app_context():
        db.create_all()
    app.run(debug=True)
