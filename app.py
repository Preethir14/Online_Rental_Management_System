
import os
import mysql.connector
from datetime import date
from functools import wraps
from flask import (
    Flask, render_template, request, redirect,
    url_for, session, flash
)
from werkzeug.security import generate_password_hash, check_password_hash
from config import Config

import uuid
from werkzeug.utils import secure_filename


app = Flask(__name__)
app.config.from_object(Config)

os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)


def get_db_connection():
    return mysql.connector.connect(
        host=Config.DB_HOST,
        user=Config.DB_USER,
        password=Config.DB_PASSWORD,
        database=Config.DB_NAME
    )


def login_required(role=None):
    def decorator(function):
        @wraps(function)
        def wrapper(*args, **kwargs):
            if "user_id" not in session:
                flash("Please login first.", "warning")
                return redirect(url_for("login"))

            if role and session.get("role") != role:
                flash("You are not authorized to access this page.", "danger")
                return redirect(url_for("home"))

            return function(*args, **kwargs)
        return wrapper
    return decorator


@app.route("/")
def home():
    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    cursor.execute("""
        SELECT p.*, u.name AS owner_name
        FROM properties p
        JOIN users u ON p.owner_id = u.id
        WHERE p.availability = 'Available'
        ORDER BY p.created_at DESC
        LIMIT 6
    """)

    properties = cursor.fetchall()
    cursor.close()
    connection.close()

    return render_template("index.html", properties=properties)


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form["name"].strip()
        email = request.form["email"].strip().lower()
        phone = request.form.get("phone", "").strip()
        password = request.form["password"]
        role = request.form.get("role", "customer")

        if role not in ("customer", "owner"):
            flash("Invalid account type.", "danger")
            return redirect(url_for("register"))

        password_hash = generate_password_hash(password)

        connection = get_db_connection()
        cursor = connection.cursor()

        try:
            cursor.execute("""
                INSERT INTO users (name, email, phone, password_hash, role)
                VALUES (%s, %s, %s, %s, %s)
            """, (name, email, phone, password_hash, role))

            connection.commit()
            flash("Registration successful. Please login.", "success")
            return redirect(url_for("login"))

        except mysql.connector.IntegrityError:
            flash("This email is already registered.", "danger")

        finally:
            cursor.close()
            connection.close()

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form["email"].strip().lower()
        password = request.form["password"]

        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute(
            "SELECT * FROM users WHERE email = %s",
            (email,)
        )
        user = cursor.fetchone()

        cursor.close()
        connection.close()

        if user and user["status"] == "Active" and check_password_hash(
            user["password_hash"], password
        ):
            session.clear()
            session["user_id"] = user["id"]
            session["name"] = user["name"]
            session["role"] = user["role"]

            flash("Welcome back!", "success")

            if user["role"] == "owner":
                return redirect(url_for("owner_dashboard"))
            elif user["role"] == "admin":
                return redirect(url_for("admin_dashboard"))

            return redirect(url_for("home"))

        flash("Invalid email, password, or inactive account.", "danger")

    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("home"))


@app.route("/owner")
@login_required("owner")
def owner_dashboard():
    return render_template("owner_dashboard.html")


# Admin dashboard

@app.route("/admin")
@login_required("admin")
def admin_dashboard():

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    cursor.execute("SELECT COUNT(*) AS total_users FROM users")
    total_users = cursor.fetchone()["total_users"]

    cursor.execute("SELECT COUNT(*) AS total_properties FROM properties")
    total_properties = cursor.fetchone()["total_properties"]

    cursor.execute("""
        SELECT COUNT(*) AS available_properties
        FROM properties
        WHERE availability = 'Available'
    """)
    available_properties = cursor.fetchone()["available_properties"]

    cursor.execute("SELECT COUNT(*) AS total_requests FROM rental_requests")
    total_requests = cursor.fetchone()["total_requests"]

    cursor.execute("""
        SELECT COUNT(*) AS pending_requests
        FROM rental_requests
        WHERE status = 'Pending'
    """)
    pending_requests = cursor.fetchone()["pending_requests"]

    cursor.execute("""
        SELECT COUNT(*) AS approved_requests
        FROM rental_requests
        WHERE status = 'Approved'
    """)
    approved_requests = cursor.fetchone()["approved_requests"]

    cursor.close()
    connection.close()

    return render_template(
        "admin_dashboard.html",
        total_users=total_users,
        total_properties=total_properties,
        available_properties=available_properties,
        total_requests=total_requests,
        pending_requests=pending_requests,
        approved_requests=approved_requests
    )

# Allowed property image formats
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}


def allowed_file(filename):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS
    )


def save_property_image(file):
    if file and file.filename and allowed_file(file.filename):
        original_name = secure_filename(file.filename)
        extension = original_name.rsplit(".", 1)[1].lower()
        unique_name = f"{uuid.uuid4().hex}.{extension}"

        file.save(
            os.path.join(app.config["UPLOAD_FOLDER"], unique_name)
        )
        return unique_name

    return None


def delete_property_image(filename):
    if filename:
        safe_name = os.path.basename(filename)
        image_path = os.path.join(
            app.config["UPLOAD_FOLDER"], safe_name
        )

        if os.path.isfile(image_path):
            os.remove(image_path)


# View owner's properties
@app.route("/owner/properties")
@login_required("owner")
def owner_properties():
    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    cursor.execute("""
        SELECT *
        FROM properties
        WHERE owner_id = %s
        ORDER BY created_at DESC
    """, (session["user_id"],))

    properties = cursor.fetchall()

    cursor.close()
    connection.close()

    return render_template(
        "owner_properties.html",
        properties=properties
    )


# Add a new property
@app.route("/owner/add-property", methods=["GET", "POST"])
@login_required("owner")
def add_property():
    if request.method == "POST":
        title = request.form["title"].strip()
        property_type = request.form["property_type"]
        location = request.form["location"].strip()
        rent = request.form["rent"]
        bedrooms = request.form.get("bedrooms") or None
        description = request.form.get("description", "").strip()
        image_file = request.files.get("image")

        try:
            rent_value = float(rent)
            bedrooms_value = int(bedrooms) if bedrooms else None

            if rent_value <= 0 or (
                bedrooms_value is not None and bedrooms_value < 0
            ):
                raise ValueError

        except ValueError:
            flash("Enter a valid rent and bedroom count.", "danger")
            return redirect(url_for("add_property"))

        if not title or not location:
            flash("Title and location are required.", "danger")
            return redirect(url_for("add_property"))

        if image_file and image_file.filename and not allowed_file(image_file.filename):
            flash("Use JPG, JPEG, PNG, or WEBP images only.", "danger")
            return redirect(url_for("add_property"))

        image_name = save_property_image(image_file)

        connection = get_db_connection()
        cursor = connection.cursor()

        try:
            cursor.execute("""
                INSERT INTO properties
                (owner_id, title, property_type, location, rent,
                 bedrooms, description, image, availability)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'Available')
            """, (
                session["user_id"],
                title,
                property_type,
                location,
                rent_value,
                bedrooms_value,
                description,
                image_name
            ))

            connection.commit()
            flash("Property added successfully!", "success")
            return redirect(url_for("owner_properties"))

        except mysql.connector.Error as error:
            connection.rollback()
            delete_property_image(image_name)
            print("Property insert error:", error)
            flash("Could not add the property. Please try again.", "danger")

        finally:
            cursor.close()
            connection.close()

    return render_template("add_property.html")


# Edit an existing property
@app.route("/owner/edit-property/<int:property_id>", methods=["GET", "POST"])
@login_required("owner")
def edit_property(property_id):
    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    cursor.execute("""
        SELECT * FROM properties
        WHERE id = %s AND owner_id = %s
    """, (property_id, session["user_id"]))

    property_data = cursor.fetchone()

    if not property_data:
        cursor.close()
        connection.close()
        flash("Property not found or access denied.", "danger")
        return redirect(url_for("owner_properties"))

    if request.method == "POST":
        title = request.form["title"].strip()
        property_type = request.form["property_type"]
        location = request.form["location"].strip()
        rent = request.form["rent"]
        bedrooms = request.form.get("bedrooms") or None
        description = request.form.get("description", "").strip()
        image_file = request.files.get("image")

        try:
            rent_value = float(rent)
            bedrooms_value = int(bedrooms) if bedrooms else None

            if rent_value <= 0 or (
                bedrooms_value is not None and bedrooms_value < 0
            ):
                raise ValueError

        except ValueError:
            cursor.close()
            connection.close()
            flash("Enter a valid rent and bedroom count.", "danger")
            return redirect(url_for("edit_property", property_id=property_id))

        if not title or not location:
            cursor.close()
            connection.close()
            flash("Title and location are required.", "danger")
            return redirect(url_for("edit_property", property_id=property_id))

        if image_file and image_file.filename and not allowed_file(image_file.filename):
            cursor.close()
            connection.close()
            flash("Use JPG, JPEG, PNG, or WEBP images only.", "danger")
            return redirect(url_for("edit_property", property_id=property_id))

        new_image = save_property_image(image_file)
        image_name = new_image or property_data["image"]

        try:
            cursor.execute("""
                UPDATE properties
                SET title = %s, property_type = %s, location = %s,
                    rent = %s, bedrooms = %s, description = %s, image = %s
                WHERE id = %s AND owner_id = %s
            """, (
                title, property_type, location, rent_value,
                bedrooms_value, description, image_name,
                property_id, session["user_id"]
            ))

            connection.commit()

            if new_image:
                delete_property_image(property_data["image"])

            flash("Property updated successfully!", "success")
            return redirect(url_for("owner_properties"))

        except mysql.connector.Error as error:
            connection.rollback()
            delete_property_image(new_image)
            print("Property update error:", error)
            flash("Could not update the property.", "danger")

        finally:
            cursor.close()
            connection.close()

        return redirect(url_for("edit_property", property_id=property_id))

    cursor.close()
    connection.close()

    return render_template(
        "edit_property.html",
        property=property_data
    )


# Delete a property
@app.route("/owner/delete-property/<int:property_id>", methods=["POST"])
@login_required("owner")
def delete_property(property_id):
    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    cursor.execute("""
        SELECT image FROM properties
        WHERE id = %s AND owner_id = %s
    """, (property_id, session["user_id"]))

    property_data = cursor.fetchone()

    if not property_data:
        cursor.close()
        connection.close()
        flash("Property not found or access denied.", "danger")
        return redirect(url_for("owner_properties"))

    try:
        cursor.execute("""
            DELETE FROM properties
            WHERE id = %s AND owner_id = %s
        """, (property_id, session["user_id"]))

        connection.commit()
        delete_property_image(property_data["image"])
        flash("Property deleted successfully.", "success")

    except mysql.connector.Error as error:
        connection.rollback()
        print("Property delete error:", error)
        flash("Could not delete the property.", "danger")

    finally:
        cursor.close()
        connection.close()

    return redirect(url_for("owner_properties"))



# CUSTOMER: Search and browse properties
@app.route("/properties")
def properties():
    location = request.args.get("location", "").strip()
    property_type = request.args.get("property_type", "").strip()
    max_rent = request.args.get("max_rent", "").strip()

    query = """
        SELECT p.*, u.name AS owner_name
        FROM properties p
        JOIN users u ON p.owner_id = u.id
        WHERE p.availability = 'Available'
    """
    values = []

    if location:
        query += " AND p.location LIKE %s"
        values.append(f"%{location}%")

    if property_type:
        query += " AND p.property_type = %s"
        values.append(property_type)

    if max_rent:
        try:
            rent_limit = float(max_rent)
            if rent_limit < 0:
                raise ValueError
            query += " AND p.rent <= %s"
            values.append(rent_limit)
        except ValueError:
            flash("Please enter a valid maximum rent.", "warning")
            return redirect(url_for("properties"))

    query += " ORDER BY p.created_at DESC"

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)
    cursor.execute(query, values)
    property_list = cursor.fetchall()

    cursor.close()
    connection.close()

    return render_template(
        "properties.html",
        properties=property_list,
        location=location,
        selected_type=property_type,
        max_rent=max_rent
    )


# CUSTOMER: View property details and submit rental request
@app.route("/property/<int:property_id>", methods=["GET", "POST"])
def property_detail(property_id):
    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    cursor.execute("""
        SELECT p.*, u.name AS owner_name,
               u.email AS owner_email, u.phone AS owner_phone
        FROM properties p
        JOIN users u ON p.owner_id = u.id
        WHERE p.id = %s
    """, (property_id,))

    property_data = cursor.fetchone()

    if not property_data:
        cursor.close()
        connection.close()
        flash("Property not found.", "danger")
        return redirect(url_for("properties"))

    if request.method == "POST":
        if session.get("role") != "customer":
            cursor.close()
            connection.close()
            flash("Please login as a customer to request a property.", "warning")
            return redirect(url_for("login"))

        if property_data["availability"] != "Available":
            cursor.close()
            connection.close()
            flash("This property is not currently available.", "warning")
            return redirect(url_for("property_detail", property_id=property_id))

        move_in_date = request.form.get("move_in_date", "")
        duration = request.form.get("duration_months", "")
        message = request.form.get("message", "").strip()

        try:
            selected_date = date.fromisoformat(move_in_date)
            duration_value = int(duration)

            if selected_date < date.today() or duration_value < 1:
                raise ValueError

        except (ValueError, TypeError):
            cursor.close()
            connection.close()
            flash("Enter a valid move-in date and rental duration.", "danger")
            return redirect(url_for("property_detail", property_id=property_id))

        try:
            cursor.execute("""
                INSERT INTO rental_requests
                (property_id, customer_id, move_in_date,
                 duration_months, message, status)
                VALUES (%s, %s, %s, %s, %s, 'Pending')
            """, (
                property_id,
                session["user_id"],
                selected_date,
                duration_value,
                message
            ))

            connection.commit()
            flash("Rental request submitted successfully!", "success")
            cursor.close()
            connection.close()
            return redirect(url_for("my_requests"))

        except mysql.connector.Error as error:
            connection.rollback()
            print("Rental request error:", error)
            flash("Could not submit your request.", "danger")

    cursor.close()
    connection.close()

    return render_template(
        "property_detail.html",
        property=property_data,
        today=date.today().isoformat()
    )


# CUSTOMER: View rental request history
@app.route("/my-requests")
@login_required("customer")
def my_requests():
    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    cursor.execute("""
        SELECT r.*, p.title, p.location, p.rent,
               p.image, u.name AS owner_name
        FROM rental_requests r
        JOIN properties p ON r.property_id = p.id
        JOIN users u ON p.owner_id = u.id
        WHERE r.customer_id = %s
        ORDER BY r.requested_at DESC
    """, (session["user_id"],))

    requests_list = cursor.fetchall()

    cursor.close()
    connection.close()

    return render_template(
        "my_requests.html",
        requests=requests_list
    )

# KEEP THIS AT THE VERY BOTTOM

# OWNER: View rental requests received for their properties
@app.route("/owner/requests")
@login_required("owner")
def owner_requests():

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    cursor.execute("""
        SELECT r.*,
               p.title,
               p.location,
               u.name AS customer_name,
               u.email AS customer_email,
               u.phone AS customer_phone
        FROM rental_requests r
        JOIN properties p ON r.property_id = p.id
        JOIN users u ON r.customer_id = u.id
        WHERE p.owner_id = %s
        ORDER BY r.requested_at DESC
    """, (session["user_id"],))

    requests_list = cursor.fetchall()

    cursor.close()
    connection.close()

    return render_template(
        "owner_requests.html",
        requests=requests_list
    )


# OWNER: Approve or reject a rental request
@app.route("/owner/update-request/<int:request_id>", methods=["POST"])
@login_required("owner")
def update_rental_request(request_id):

    action = request.form.get("action")

    if action not in ["approve", "reject"]:
        flash("Invalid request action.", "danger")
        return redirect(url_for("owner_requests"))

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    cursor.execute("""
        SELECT r.id, r.status, p.owner_id
        FROM rental_requests r
        JOIN properties p ON r.property_id = p.id
        WHERE r.id = %s
    """, (request_id,))

    rental_request = cursor.fetchone()

    if not rental_request or rental_request["owner_id"] != session["user_id"]:
        cursor.close()
        connection.close()
        flash("Rental request not found or access denied.", "danger")
        return redirect(url_for("owner_requests"))

    if rental_request["status"] != "Pending":
        cursor.close()
        connection.close()
        flash("This request has already been processed.", "warning")
        return redirect(url_for("owner_requests"))

    new_status = "Approved" if action == "approve" else "Rejected"

    cursor.execute("""
        UPDATE rental_requests
        SET status = %s
        WHERE id = %s
    """, (new_status, request_id))

    connection.commit()

    cursor.close()
    connection.close()

    flash(f"Rental request {new_status.lower()} successfully!", "success")

    return redirect(url_for("owner_requests"))


# ADMIN: View all registered users
@app.route("/admin/users")
@login_required("admin")
def admin_users():

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    cursor.execute("""
        SELECT id, name, email, phone, role, status, created_at
        FROM users
        ORDER BY created_at DESC
    """)

    users_list = cursor.fetchall()

    cursor.close()
    connection.close()

    return render_template(
        "admin_users.html",
        users=users_list
    )


# ADMIN: Block or unblock a user
@app.route("/admin/toggle-user/<int:user_id>", methods=["POST"])
@login_required("admin")
def toggle_user_status(user_id):

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    cursor.execute("""
        SELECT id, role, status
        FROM users
        WHERE id = %s
    """, (user_id,))

    selected_user = cursor.fetchone()

    if not selected_user:
        cursor.close()
        connection.close()
        flash("User not found.", "danger")
        return redirect(url_for("admin_users"))

    if selected_user["role"] == "admin":
        cursor.close()
        connection.close()
        flash("Administrator accounts cannot be blocked here.", "warning")
        return redirect(url_for("admin_users"))

    new_status = (
        "Blocked"
        if selected_user["status"] == "Active"
        else "Active"
    )

    cursor.execute("""
        UPDATE users
        SET status = %s
        WHERE id = %s
    """, (new_status, user_id))

    connection.commit()

    cursor.close()
    connection.close()

    flash(f"User {new_status.lower()} successfully!", "success")

    return redirect(url_for("admin_users"))


# ADMIN: View all properties
@app.route("/admin/properties")
@login_required("admin")
def admin_properties():

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    cursor.execute("""
        SELECT p.*, u.name AS owner_name
        FROM properties p
        JOIN users u ON p.owner_id = u.id
        ORDER BY p.created_at DESC
    """)

    properties_list = cursor.fetchall()

    cursor.close()
    connection.close()

    return render_template(
        "admin_properties.html",
        properties=properties_list
    )


# ADMIN: View all rental requests
@app.route("/admin/requests")
@login_required("admin")
def admin_requests():

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    cursor.execute("""
        SELECT r.*,
               p.title,
               p.location,
               customer.name AS customer_name,
               customer.email AS customer_email,
               owner.name AS owner_name,
               owner.email AS owner_email
        FROM rental_requests r
        JOIN properties p ON r.property_id = p.id
        JOIN users customer ON r.customer_id = customer.id
        JOIN users owner ON p.owner_id = owner.id
        ORDER BY r.requested_at DESC
    """)

    requests_list = cursor.fetchall()

    cursor.close()
    connection.close()

    return render_template(
        "admin_requests.html",
        requests=requests_list
    )


if __name__ == "__main__":
    app.run(debug=True)

