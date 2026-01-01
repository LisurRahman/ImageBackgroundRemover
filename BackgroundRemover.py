import os
import sys
from flask import Flask, render_template, request, send_file, jsonify, send_from_directory
from werkzeug.utils import secure_filename
from PIL import Image
import io

# Check Python version
python_version = sys.version_info
print(f"Python version: {python_version.major}.{python_version.minor}.{python_version.micro}")

# Try to import rembg
try:
    from rembg import remove
    REMBG_AVAILABLE = True
    print("✓ rembg imported successfully")
except ImportError as e:
    REMBG_AVAILABLE = False
    print(f"✗ rembg not available: {e}")

app = Flask(__name__)

# Configuration for Render
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', os.urandom(24).hex())
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB

# Use absolute paths for Render
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
app.config['UPLOAD_FOLDER'] = os.path.join(BASE_DIR, 'static', 'uploads')
app.config['RESULT_FOLDER'] = os.path.join(BASE_DIR, 'static', 'results')

# Allowed extensions
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'webp', 'bmp'}

# Create folders if they don't exist
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
os.makedirs(app.config['RESULT_FOLDER'], exist_ok=True)

# Add cleanup for old files (Render has ephemeral storage)
import time
import threading
from datetime import datetime, timedelta

def cleanup_old_files():
    """Remove files older than 1 hour"""
    while True:
        try:
            current_time = time.time()
            for folder in [app.config['UPLOAD_FOLDER'], app.config['RESULT_FOLDER']]:
                if os.path.exists(folder):
                    for filename in os.listdir(folder):
                        file_path = os.path.join(folder, filename)
                        if os.path.isfile(file_path):
                            # Remove files older than 1 hour
                            if current_time - os.path.getmtime(file_path) > 3600:
                                os.remove(file_path)
                                print(f"Cleaned up: {filename}")
        except Exception as e:
            print(f"Cleanup error: {e}")
        
        # Run every 30 minutes
        time.sleep(1800)

# Start cleanup thread in production
if not os.environ.get('FLASK_DEBUG'):
    cleanup_thread = threading.Thread(target=cleanup_old_files, daemon=True)
    cleanup_thread.start()

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

@app.route('/')
def index():
    if not REMBG_AVAILABLE:
        return render_template('error.html', 
                             error="Service Unavailable", 
                             message="Background removal service is temporarily unavailable.")
    return render_template('index.html')

@app.route('/remove-bg', methods=['POST'])
def remove_background():
    if not REMBG_AVAILABLE:
        return jsonify({'error': 'Background removal service is unavailable. Please try again later.'}), 503
    
    if 'image' not in request.files:
        return jsonify({'error': 'No file uploaded'}), 400
    
    file = request.files['image']
    
    if file.filename == '':
        return jsonify({'error': 'No file selected'}), 400
    
    if not allowed_file(file.filename):
        return jsonify({'error': 'File type not allowed. Use PNG, JPG, JPEG, WEBP, or BMP'}), 400
    
    try:
        # Validate file size
        file.seek(0, 2)  # Seek to end
        file_size = file.tell()
        file.seek(0)  # Reset to beginning
        
        if file_size > app.config['MAX_CONTENT_LENGTH']:
            return jsonify({'error': f'File too large. Maximum size is 16MB.'}), 400
        
        # Read image file
        input_image = file.read()
        
        # Remove background
        output_image = remove(input_image)
        
        # Convert to PIL Image
        image = Image.open(io.BytesIO(output_image))
        
        # Generate unique filename
        original_filename = secure_filename(file.filename)
        base_name = os.path.splitext(original_filename)[0]
        timestamp = int(time.time())
        result_filename = f"{base_name}_{timestamp}_nobg.png"
        result_path = os.path.join(app.config['RESULT_FOLDER'], result_filename)
        
        # Save result
        image.save(result_path, 'PNG')
        
        # Save original (optional, for display)
        original_filename_saved = f"{base_name}_{timestamp}_original{os.path.splitext(original_filename)[1]}"
        original_path = os.path.join(app.config['UPLOAD_FOLDER'], original_filename_saved)
        file.seek(0)
        file.save(original_path)
        
        # Return URLs (Render will serve static files from /static/)
        return jsonify({
            'success': True,
            'original': f'/static/uploads/{original_filename_saved}',
            'result': f'/static/results/{result_filename}',
            'filename': result_filename,
            'message': 'Background removed successfully!'
        })
        
    except Exception as e:
        print(f"Background removal error: {str(e)}")
        return jsonify({'error': 'Failed to process image. Please try again.'}), 500

@app.route('/download/<filename>')
def download_file(filename):
    try:
        result_path = os.path.join(app.config['RESULT_FOLDER'], filename)
        return send_file(
            result_path,
            as_attachment=True,
            download_name=filename
        )
    except FileNotFoundError:
        return jsonify({'error': 'File not found'}), 404

@app.route('/health')
def health_check():
    """Health check endpoint for Render"""
    return jsonify({
        'status': 'healthy',
        'service': 'background-remover',
        'rembg_available': REMBG_AVAILABLE,
        'timestamp': datetime.now().isoformat()
    })

# Add static file serving (important for Render)
@app.route('/static/<path:path>')
def serve_static(path):
    return send_from_directory('static', path)

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=False)