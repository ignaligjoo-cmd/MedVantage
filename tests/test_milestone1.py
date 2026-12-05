import pytest
from app import create_app
from app.extensions import db
from app.models import User, Medicine, Barcode, Batch

class TestConfig:
    TESTING = True
    SECRET_KEY = "test-secret-key"
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    WTF_CSRF_ENABLED = False
    SESSION_COOKIE_SECURE = False
    ENVIRONMENT = "test"

@pytest.fixture()
def app():
    app = create_app(TestConfig)
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()

@pytest.fixture()
def client(app):
    return app.test_client()

def make_user(role="admin", email="admin@example.test", password="strong-password-123"):
    user = User(full_name="Test User", email=email, role=role)
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    return user

def sign_in(client, email="admin@example.test", password="strong-password-123"):
    return client.post("/login", data={"email": email, "password": password}, follow_redirects=True)

def test_health_endpoint(app, client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json["database"] == "connected"

def test_first_admin_setup(client):
    response = client.post("/setup", data={"full_name": "Test Admin", "email": "admin@example.test", "password": "strong-password-123"}, follow_redirects=True)
    assert response.status_code == 200
    assert b"Administrator account created" in response.data
    second = client.get("/setup", follow_redirects=True)
    assert b"already complete" in second.data

def test_login_and_logout(client):
    make_user()
    response = sign_in(client)
    assert b"Dashboard" in response.data
    response = client.post("/logout", follow_redirects=True)
    assert b"signed out" in response.data

def test_password_lockout_after_five_failures(app, client):
    make_user()
    for _ in range(5):
        response = client.post("/login", data={"email": "admin@example.test", "password": "wrong"})
    assert response.status_code in (200, 429)
    user = User.query.filter_by(email="admin@example.test").one()
    assert user.failed_login_attempts == 5
    assert user.locked_until is not None

def test_viewer_cannot_create_medicine(client):
    make_user(role="viewer")
    sign_in(client)
    response = client.get("/medicines/new")
    assert response.status_code == 403

def test_admin_can_create_and_edit_medicine(client, app):
    make_user()
    sign_in(client)
    response = client.post("/medicines/new", data={
        "generic_name": "Paracetamol", "brand_name": "Sample", "strength": "500 mg",
        "dosage_form": "Tablet", "minimum_stock": "10", "barcode": "202600000011",
        "symbology": "CODE_128", "is_internal": "on"
    }, follow_redirects=True)
    assert response.status_code == 200
    med = Medicine.query.filter_by(generic_name="Paracetamol").one()
    barcode = Barcode.query.filter_by(code="202600000011").one()
    assert barcode.is_internal is True
    assert barcode.symbology == "CODE_128"
    response = client.post(f"/medicines/{med.id}/edit", data={
        "generic_name": "Paracetamol", "brand_name": "Updated", "strength": "500 mg",
        "dosage_form": "Tablet", "minimum_stock": "12", "barcode": "202600000011",
        "symbology": "CODE_128", "is_internal": "on"
    }, follow_redirects=True)
    assert response.status_code == 200
    assert Medicine.query.get(med.id).brand_name == "Updated"

def test_barcode_lookup_works_for_custom_internal_codes(client, app):
    make_user()
    med = Medicine(generic_name="Cetirizine", strength="10 mg", minimum_stock=5)
    db.session.add(med)
    db.session.flush()
    db.session.add(Barcode(code="202600000012", symbology="CODE_128", is_internal=True, medicine=med))
    db.session.add(Batch(medicine=med, batch_number="BATCH-01", quantity=24))
    db.session.commit()
    sign_in(client)
    response = client.post("/barcode/lookup", json={"code": "202600000012"})
    assert response.status_code == 200
    assert response.json["medicine"]["generic_name"] == "Cetirizine"
    assert response.json["medicine"]["total_stock"] == 24

def test_duplicate_barcode_rejected(client):
    make_user()
    first = Medicine(generic_name="Medicine A")
    second = Medicine(generic_name="Medicine B")
    db.session.add_all([first, second]); db.session.flush()
    db.session.add(Barcode(code="ABC123", symbology="CODE_128", is_internal=True, medicine=first)); db.session.commit()
    sign_in(client)
    response = client.post("/medicines/new", data={"generic_name":"Medicine C", "barcode":"ABC123", "minimum_stock":"0"}, follow_redirects=True)
    assert b"already assigned" in response.data
    assert Medicine.query.filter_by(generic_name="Medicine C").count() == 0
