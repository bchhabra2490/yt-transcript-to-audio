# This file can be used to run the Flask app directly
# For production, use: gunicorn app:app
from app import app

if __name__ == "__main__":
    app.run(debug=True, host="0.0.0.0", port=5000)
