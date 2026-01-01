import os
import sys
from flask import Flask, render_template, request, send_file, jsonify, send_from_directory
import io
import time
import traceback

# Configuration
app = Flask(__name__)

# Get PORT from Render environment
port = int(os.environ.get('PORT', 5000))

# Try to import rembg (with fallback for build phase)
REMBG_AVAILABLE = False
remove_function = None

try:
    from rembg import remove
    REMBG_AVAILABLE = True
    remove_function = remove
    print("✓ Rembg loaded successfully")
except ImportError as e:
    print(f"✗ Rembg import failed: {e}")
    REMBG_AVAILABLE = False
except Exception as e:
    print(f"✗ Error loading rembg: {e}")
    REMBG_AVAILABLE = False

# App configuration
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'dev-key-12345')
app.config['MAX_CONTENT_LENGTH'] = 8 * 1024 * 1024  # 8MB for free tier

# Use /tmp for Render's ephemeral storage
if 'RENDER' in os.environ:
    BASE_DIR = '/tmp'
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

app.config['UPLOAD_FOLDER'] = os.path.join(BASE_DIR, 'uploads')
app.config['RESULT_FOLDER'] = os.path.join(BASE_DIR, 'results')

# Create directories
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
os.makedirs(app.config['RESULT_FOLDER'], exist_ok=True)

# Allowed file types
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'webp'}

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

@app.route('/')
def home():
    """Home page"""
    return render_template('index.html', service_available=REMBG_AVAILABLE)

@app.route('/remove-bg', methods=['POST'])
def remove_background():
    """Process image to remove background"""
    if not REMBG_AVAILABLE:
        return jsonify({
            'success': False,
            'error': 'Background removal service is currently unavailable. Please refresh and try again.'
        }), 503
    
    # Check if file was uploaded
    if 'image' not in request.files:
        return jsonify({'success': False, 'error': 'No file uploaded'}), 400
    
    file = request.files['image']
    
    # Check if file is selected
    if file.filename == '':
        return jsonify({'success': False, 'error': 'No file selected'}), 400
    
    # Check file type
    if not allowed_file(file.filename):
        return jsonify({
            'success': False,
            'error': 'File type not allowed. Please use PNG, JPG, or WEBP format.'
        }), 400
    
    try:
        # Read file
        file_bytes = file.read()
        
        # Check file size
        if len(file_bytes) > app.config['MAX_CONTENT_LENGTH']:
            return jsonify({
                'success': False,
                'error': f'File too large. Maximum size is 8MB.'
            }), 400
        
        # Remove background
        result_bytes = remove_function(file_bytes)
        
        # Generate unique filename
        import hashlib
        timestamp = str(int(time.time()))
        file_hash = hashlib.md5(file_bytes).hexdigest()[:8]
        result_filename = f"nobg_{timestamp}_{file_hash}.png"
        result_path = os.path.join(app.config['RESULT_FOLDER'], result_filename)
        
        # Save result
        from PIL import Image
        img = Image.open(io.BytesIO(result_bytes))
        img.save(result_path, 'PNG')
        
        # Return success with download link
        return jsonify({
            'success': True,
            'download_url': f'/download/{result_filename}',
            'filename': result_filename,
            'message': 'Background removed successfully!'
        })
        
    except Exception as e:
        print(f"Error processing image: {e}")
        print(traceback.format_exc())
        return jsonify({
            'success': False,
            'error': 'Failed to process image. Please try with a different image.'
        }), 500

@app.route('/download/<filename>')
def download(filename):
    """Download processed image"""
    try:
        file_path = os.path.join(app.config['RESULT_FOLDER'], filename)
        return send_file(
            file_path,
            as_attachment=True,
            download_name=filename,
            mimetype='image/png'
        )
    except FileNotFoundError:
        return jsonify({'error': 'File not found or expired'}), 404

@app.route('/health')
def health():
    """Health check endpoint"""
    return jsonify({
        'status': 'ok',
        'service': 'background-remover',
        'rembg_available': REMBG_AVAILABLE,
        'timestamp': time.time()
    })

@app.route('/static/<path:filename>')
def serve_static(filename):
    """Serve static files"""
    return send_from_directory('static', filename)

if __name__ == '__main__':
    print(f"Starting server on port {port}")
    print(f"Rembg available: {REMBG_AVAILABLE}")
    print(f"Upload folder: {app.config['UPLOAD_FOLDER']}")
    
    # For production, use gunicorn (handled by Procfile)
    # For local, use Flask development server
    app.run(host='0.0.0.0', port=port, debug=False)