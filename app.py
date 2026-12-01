from flask import Flask
from config import Config, ensure_directories
from database import init_db
from routes import main_bp
from datetime import datetime

def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)

    ensure_directories()
    init_db()
    @app.template_filter('short_date')
    def short_date_filter(value):
        if not value:
            return ''
        try:
            dt = datetime.strptime(value, "%d %b %Y %H:%M:%S UTC")
            return dt.strftime("%d/%m/%Y")
        except ValueError:
            return value
        
    @app.template_filter('gmt_date')
    def gmt_date_filter(value):
        if not value:
            return ''
        try:
            dt = datetime.strptime(value, "%d %b %Y %H:%M:%S UTC")
            return dt.strftime("%a %b %d %H:%M:%S GMT %Y")
        except ValueError:
            return value
        
    app.register_blueprint(main_bp)
    return app


app = create_app()

if __name__ == '__main__':
    app.run(
        debug=False,
        host='0.0.0.0',
        port=5000
    )