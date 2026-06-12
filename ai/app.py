from flask import Flask, request, jsonify
from flask_cors import CORS
import torch
import torch.nn as nn
from torchvision import transforms
from PIL import Image
import io
import base64
from datetime import datetime
import os


app = Flask(__name__)
CORS(app)

# Global variables
model = None
device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
IMG_SIZE = (256, 256)

# Import pretrained models
from torchvision import models

def create_model():
    """
    Create ResNet18 with custom FC layer
    Architecture matches the trained model (fc.1 with 1 output)
    """
    # Load ResNet18 architecture (without pretrained weights)
    model = models.resnet18(pretrained=False)
    
    # Replace FC layer to match trained model structure
    # Original model has fc as Sequential with dropout + linear
    model.fc = nn.Sequential(
        nn.Dropout(0.5),
        nn.Linear(512, 1)  # Binary classification with 1 output
    )
    
    return model

# Image preprocessing pipeline
def get_transform():
    """Image preprocessing for inference"""
    return transforms.Compose([
        transforms.Resize(IMG_SIZE),
        transforms.ToTensor(),
        transforms.Normalize(
            mean=[0.485, 0.456, 0.406],  # ImageNet standard
            std=[0.229, 0.224, 0.225]
        )
    ])

def load_model():
    """Load the trained PyTorch model"""
    global model
    
    try:
        print("📦 Loading PyTorch ResNet18 model...")
        
        # Create model with custom FC layer
        model = create_model()
        
        # Load weights
        state_dict = torch.load('final_model.pth', map_location=device)
        
        # Load state dict
        model.load_state_dict(state_dict)
        
        model.to(device)
        model.eval()
        
        print(f"✅ Model loaded successfully on {device}!")
        print(f"📊 Architecture: ResNet18 (custom FC layer)")
        print(f"📊 Model parameters: {sum(p.numel() for p in model.parameters()):,}")
        
        return True
        
    except Exception as e:
        print(f"❌ Error loading model: {str(e)}")
        import traceback
        traceback.print_exc()
        return False

def preprocess_image(image_data):
    """Preprocess image for model prediction"""
    try:
        # Load image
        if isinstance(image_data, bytes):
            image = Image.open(io.BytesIO(image_data))
        else:
            image = image_data
        
        # Convert to RGB
        if image.mode != 'RGB':
            image = image.convert('RGB')
        
        # Apply transformations
        transform = get_transform()
        img_tensor = transform(image)
        
        # Add batch dimension
        img_tensor = img_tensor.unsqueeze(0)
        
        return img_tensor
        
    except Exception as e:
        print(f"❌ Error preprocessing image: {str(e)}")
        return None

def predict_leaf(image_data):
    """Make prediction on leaf image (Binary Classification with Sigmoid)"""
    try:
        # Preprocess
        img_tensor = preprocess_image(image_data)
        if img_tensor is None:
            return None
        
        # Move to device
        img_tensor = img_tensor.to(device)
        
        # Predict
        with torch.no_grad():
            output = model(img_tensor)  # Output shape: [1, 1]
            probability = torch.sigmoid(output).item()  # Convert to probability [0, 1]
        
        # Interpret result
        # probability > 0.5 → healthy (class 1)
        # probability <= 0.5 → diseased (class 0)
        if probability >= 0.5:
            predicted_class = 'healthy'
            confidence_score = probability
        else:
            predicted_class = 'diseased'
            confidence_score = 1.0 - probability
        
        # Create predictions for both classes
        # Note: probability is for "healthy" class
        top_predictions = [
            {
                'label': 'healthy',
                'confidence': float(probability)
            },
            {
                'label': 'diseased',
                'confidence': float(1.0 - probability)
            }
        ]
        
        # Sort by confidence (highest first)
        top_predictions.sort(key=lambda x: x['confidence'], reverse=True)
        
        result = {
            'predicted_class': predicted_class,
            'confidence': confidence_score,
            'top_3_predictions': top_predictions,
            'timestamp': datetime.now().isoformat()
        }
        
        print(f"🍃 Prediction: {predicted_class} ({confidence_score:.2%}) | Raw sigmoid: {probability:.4f}")
        
        return result
        
    except Exception as e:
        print(f"❌ Error during prediction: {str(e)}")
        import traceback
        traceback.print_exc()
        return None

@app.route('/health', methods=['GET'])
def health_check():
    """Health check endpoint"""
    status = {
        'status': 'healthy',
        'model_loaded': model is not None,
        'device': str(device),
        'framework': 'PyTorch',
        'timestamp': datetime.now().isoformat()
    }
    return jsonify(status), 200

@app.route('/predict', methods=['POST'])
def predict():
    """Endpoint to receive image and return prediction"""
    try:
        # Check if model is loaded
        if model is None:
            return jsonify({
                'error': 'Model not loaded',
                'message': 'AI model is not ready'
            }), 503
        
        # Check if image is in request
        if 'image' not in request.files and 'image' not in request.form:
            return jsonify({
                'error': 'No image provided',
                'message': 'Please provide an image file or base64 data'
            }), 400
        
        # Get image data
        if 'image' in request.files:
            image_file = request.files['image']
            image_data = image_file.read()
        else:
            base64_data = request.form['image']
            if ',' in base64_data:
                base64_data = base64_data.split(',')[1]
            image_data = base64.b64decode(base64_data)
        
        # Make prediction
        result = predict_leaf(image_data)
        
        if result is None:
            return jsonify({
                'error': 'Prediction failed',
                'message': 'Unable to process image'
            }), 500
        
        print(f"✅ Prediction: {result['predicted_class']} ({result['confidence']:.2%})")
        
        return jsonify({
            'success': True,
            'data': result
        }), 200
        
    except Exception as e:
        print(f"❌ Error in predict endpoint: {str(e)}")
        import traceback
        traceback.print_exc()
        return jsonify({
            'error': 'Internal server error',
            'message': str(e)
        }), 500

@app.route('/predict_esp32', methods=['POST'])
def predict_esp32():
    """Optimized endpoint for ESP32-cam"""
    try:
        if model is None:
            return jsonify({'error': 'Model not ready'}), 503
        
        image_data = request.data
        
        if not image_data:
            return jsonify({'error': 'No image data'}), 400
        
        result = predict_leaf(image_data)
        
        if result is None:
            return jsonify({'error': 'Prediction failed'}), 500
        
        return jsonify({
            'class': result['predicted_class'],
            'conf': round(result['confidence'], 2)
        }), 200
        
    except Exception as e:
        print(f"❌ Error in ESP32 endpoint: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/classes', methods=['GET'])
def get_classes():
    """Get list of available classes"""
    try:
        classes = ['diseased', 'healthy']
        return jsonify({
            'classes': classes,
            'total': len(classes)
        }), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500

if __name__ == '__main__':
    print("🚀 Starting AI Server (PyTorch ResNet18)...")
    print("📦 Loading model and dependencies...")
    
    # Check for GPU
    if torch.cuda.is_available():
        print(f"✅ GPU available: {torch.cuda.get_device_name(0)}")
    else:
        print("ℹ️  Running on CPU")
    
    # Load model
    if load_model():
        print("\n✅ Server ready!")
        print("📡 Listening on http://0.0.0.0:5000")
        print("\nAvailable endpoints:")
        print("  - GET  /health          - Health check")
        print("  - POST /predict         - Image prediction (web)")
        print("  - POST /predict_esp32   - Image prediction (ESP32)")
        print("  - GET  /classes         - Get available classes")
        print("\n💡 Model Info:")
        print("   Architecture: ResNet18 (custom FC with dropout)")
        print("   Output: Binary classification (diseased/healthy)")
        print("   Activation: Sigmoid (1 output neuron)")
        
        app.run(host='0.0.0.0', port=5000, debug=False)
    else:
        print("❌ Failed to load model. Server not started.")
        print("\n🔧 Model structure detected:")
        print("   - ResNet18 backbone")
        print("   - Custom FC: Dropout + Linear(512, 1)")
        print("   - Sigmoid activation for binary classification")