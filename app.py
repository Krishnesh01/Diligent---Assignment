from flask import Flask, request, jsonify, session, render_template
from pymongo import MongoClient
from werkzeug.security import generate_password_hash, check_password_hash
from bson.objectid import ObjectId
from functools import wraps
from datetime import datetime
import json

# --- Flask App Initialization ---
app = Flask(__name__)
# IMPORTANT: Replace 'your_strong_secret_key_here' with a long, random string in production
app.secret_key = 'a_very_secret_key_for_session_management' 

# --- MongoDB Setup ---
# NOTE: Ensure MongoDB is running locally on the default port 27017
MONGO_URI = "mongodb://localhost:27017/" 
client = MongoClient(MONGO_URI)
db = client.ecommerce_db # Database name
users_collection = db.users
products_collection = db.products
carts_collection = db.carts

# --- Helper Functions ---

# Custom JSON encoder for Flask to handle MongoDB's ObjectId and datetime
class MongoJSONEncoder(json.JSONEncoder):
    def default(self, o):
        if isinstance(o, ObjectId):
            return str(o)
        if isinstance(o, datetime):
            return o.isoformat()
        return json.JSONEncoder.default(self, o)

app.json_encoder = MongoJSONEncoder

# Decorator to check for authenticated user via Flask session
def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            return jsonify({"message": "Unauthorized access. Please log in."}), 401
        return f(*args, **kwargs)
    return decorated_function

# --- UI Route ---
@app.route('/')
def index():
    """Serves the main frontend application."""
    return render_template('index.html')

# --- API Routes ---

## AUTHENTICATION ##

@app.route('/auth/register', methods=['POST'])
def register():
    data = request.json
    if not all(k in data for k in ('email', 'password', 'name')):
        return jsonify({"message": "Missing email, password, or name"}), 400

    if users_collection.find_one({'email': data['email']}):
        return jsonify({"message": "User already exists with this email"}), 409

    hashed_password = generate_password_hash(data['password'], method='sha256')
    
    user_data = {
        'email': data['email'],
        'password': hashed_password,
        'name': data['name'],
        'is_admin': data.get('is_admin', False),
        'created_at': datetime.utcnow()
    }
    
    users_collection.insert_one(user_data)
    return jsonify({"message": "User registered successfully"}), 201

@app.route('/auth/login', methods=['POST'])
def login():
    data = request.json
    user = users_collection.find_one({'email': data['email']})

    if user and check_password_hash(user['password'], data['password']):
        # Set Flask session variables
        session['user_id'] = str(user['_id'])
        session['user_name'] = user['name']
        return jsonify({
            "message": "Login successful", 
            "user_id": str(user['_id']),
            "user_name": user['name']
        }), 200
    
    return jsonify({"message": "Invalid email or password"}), 401

@app.route('/auth/logout', methods=['POST'])
def logout():
    session.pop('user_id', None)
    session.pop('user_name', None)
    return jsonify({"message": "Logged out successfully"}), 200

## PRODUCT CATALOG ##

@app.route('/products', methods=['GET'])
def get_products():
    """Retrieves the list of all products."""
    products = list(products_collection.find({}))
    return jsonify(products), 200

@app.route('/products/<id>', methods=['GET'])
def get_product_by_id(id):
    """Retrieves a single product by ID."""
    try:
        product = products_collection.find_one({'_id': ObjectId(id)})
        if product:
            return jsonify(product), 200
        return jsonify({"message": "Product not found"}), 404
    except Exception:
        return jsonify({"message": "Invalid product ID format"}), 400

## SHOPPING CART ##

@app.route('/cart', methods=['GET'])
@login_required
def view_cart():
    """Views the authenticated user's shopping cart."""
    user_id = session['user_id'] 

    cart = carts_collection.find_one({'user_id': ObjectId(user_id)})
    
    if not cart or not cart.get('items'):
        return jsonify({"message": "Cart is empty", "items": []}), 200

    return jsonify(cart), 200


@app.route('/cart/add', methods=['POST'])
@login_required
def add_to_cart():
    """Adds a product to the user's shopping cart."""
    user_id = session['user_id']
    data = request.json
    product_id = data.get('product_id')
    quantity = data.get('quantity', 1)
    
    if not product_id or not isinstance(quantity, int) or quantity < 1:
        return jsonify({"message": "Missing product_id or invalid quantity"}), 400

    try:
        obj_product_id = ObjectId(product_id)
    except Exception:
        return jsonify({"message": "Invalid product ID format"}), 400

    # Check if product exists and has stock
    product = products_collection.find_one({'_id': obj_product_id})
    if not product:
        return jsonify({"message": "Product not found"}), 404
    if product['stock_quantity'] < quantity:
        return jsonify({"message": f"Not enough stock. Available: {product['stock_quantity']}"}), 400
    
    # Logic to update existing item or push new item
    cart = carts_collection.find_one({'user_id': ObjectId(user_id)})
    
    if cart:
        # Check if product is already in cart
        update_result = carts_collection.update_one(
            {'user_id': ObjectId(user_id), 'items.product_id': obj_product_id},
            {'$inc': {'items.$.quantity': quantity}}
        )
        if update_result.modified_count == 0:
            # Item not found in cart, push new item
            carts_collection.update_one(
                {'user_id': ObjectId(user_id)},
                {'$push': {'items': {'product_id': obj_product_id, 'quantity': quantity}}}
            )
    else:
        # Create a new cart
        carts_collection.insert_one({
            'user_id': ObjectId(user_id),
            'items': [{'product_id': obj_product_id, 'quantity': quantity}],
            'created_at': datetime.utcnow()
        })
    
    return jsonify({"message": "Product added to cart"}), 200

# --- Setup and Run ---

def initialize_data():
    """Inserts sample data if products collection is empty."""
    if products_collection.count_documents({}) == 0:
        products_collection.insert_many([
            {'name': 'Laptop Pro 13', 'description': 'High-performance computing.', 'price': 1200.00, 'stock_quantity': 10},
            {'name': 'Wireless Mouse', 'description': 'Ergonomic and silent.', 'price': 25.50, 'stock_quantity': 50},
            {'name': 'Mechanical Keyboard', 'description': 'RGB backlight, tactile switches.', 'price': 80.00, 'stock_quantity': 20},
            {'name': 'External SSD 1TB', 'description': 'Fast and portable storage.', 'price': 99.99, 'stock_quantity': 15},
        ])
        print("Sample products initialized.")

if __name__ == '__main__':
    initialize_data()
    print("Flask app running on http://127.0.0.1:5000/")
    app.run(debug=True)
