"""Run SKAGEN Application"""
from app import app, init_db
if __name__ == '__main__':
    print("\n" + "="*55)
    print("  ★  SKAGEN – Workforce Management System  ★")
    print("="*55)
    print("  Initializing database...")
    init_db()
    print("  ✔ Database ready")
    print("  ✔ Admins: admin1@skagen.com / admin2@skagen.com")
    print("  ✔ Password: Skagen@123")
    print("  → Running at: http://localhost:5000")
    print("="*55 + "\n")
    app.run(debug=True, host='0.0.0.0', port=5000)
