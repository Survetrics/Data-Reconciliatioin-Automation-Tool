"""Start the web app on your own PC:  python run.py  then open http://127.0.0.1:5000

Needs APP_PASSWORD (12+ characters) and LOCAL_DEV=1 in the environment. Online, gunicorn starts it instead.
"""
from flask_app import app

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, threaded=True)
