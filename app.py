import mysql.connector
from flask import Flask, render_template, request, redirect, url_for, session, flash
# from werkzeug.security import generate_password_hash, check_password_hash # REMOVED - We are not hashing
from functools import wraps
import datetime
import csv
from io import StringIO # For CSV in memory
from flask import Response


# Import database configuration
from db_config import DB_CONFIG

# --- Flask App Initialization ---
app = Flask(__name__)
# IMPORTANT: Use a strong, random secret key and keep it safe (e.g., environment variable)
app.secret_key = 'your_very_secret_complex_random_key_please_change'

# --- Database Connection ---
def get_db_connection():
    """Establishes a connection to the MySQL database."""
    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        return conn
    except mysql.connector.Error as err:
        flash(f"Database Connection Error: {err}", "danger")
        print(f"Error connecting to database: {err}") # Log to console
        return None

# --- Decorators for Access Control ---
def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            flash('Please log in to access this page.', 'warning')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

def role_required(required_role):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if 'user_id' not in session:
                flash('Please log in to access this page.', 'warning')
                return redirect(url_for('login'))
            user_role = session.get('role')
            if user_role != required_role:
                flash(f'You do not have permission. Requires {required_role} role.', 'danger')
                return redirect(url_for('dashboard'))
            return f(*args, **kwargs)
        return decorated_function
    return decorator

admin_required = role_required('Admin')
jailor_required = role_required('Jailor')
visitor_required = role_required('Visitor')

# --- Routes ---

@app.route('/')
def index():
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))

@app.route('/login', methods=['GET', 'POST'])
def login():
    if 'user_id' in session:
        return redirect(url_for('dashboard'))

    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password'] # Plain password from form

        conn = get_db_connection()
        if not conn:
             return render_template('login.html')

        cursor = conn.cursor(dictionary=True)
        try:
            # Select the plain password column
            cursor.execute("SELECT * FROM Users WHERE username = %s AND is_active = TRUE", (username,))
            user = cursor.fetchone()

            # Direct password comparison (INSECURE)
            if user and user['password_plain'] == password:
                session['user_id'] = user['user_id']
                session['username'] = user['username']
                session['role'] = user['role']
                session['full_name'] = user['full_name']
                flash('Login successful!', 'success')
                return redirect(url_for('dashboard'))
            else:
                flash('Invalid username or password, or account inactive.', 'danger')
        except mysql.connector.Error as err:
            flash(f"Login Database Error: {err}", "danger")
            print(f"Login DB Error: {err}")
        finally:
            if cursor: cursor.close()
            if conn and conn.is_connected(): conn.close()

    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    flash('You have been logged out.', 'info')
    return redirect(url_for('login'))

@app.route('/dashboard')
@login_required
def dashboard():
    role = session.get('role')
    if role == 'Admin':
        return render_template('admin_dashboard.html')
    elif role == 'Jailor':
        return render_template('jailor_dashboard.html')
    elif role == 'Visitor':
        return render_template('visitor_dashboard.html')
    else:
        flash('Invalid user role encountered. Logging out.', 'danger')
        session.clear()
        return redirect(url_for('login'))

# --- Admin Routes ---
@app.route('/admin/users', endpoint='list_users')
@admin_required
def list_users():
    conn = get_db_connection()
    if not conn: return redirect(url_for('dashboard'))
    users = []
    cursor = conn.cursor(dictionary=True) # Ensure cursor is initialized
    try:
        cursor.execute("SELECT user_id, username, role, full_name, is_active FROM Users ORDER BY role, username")
        users = cursor.fetchall()
    except mysql.connector.Error as err:
        flash(f"Error fetching users: {err}", "danger")
        print(f"List Users DB Error: {err}")
    finally:
        if cursor: cursor.close()
        if conn and conn.is_connected(): conn.close()

    return render_template('users_list.html', users=users)

@app.route('/admin/add_user', methods=['GET', 'POST'], endpoint='add_user')
@admin_required
def add_user():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password'] # Plain password from form
        role = request.form['role']
        full_name = request.form['full_name']
        relationship = request.form.get('relationship', None)

        if not username or not password or not role or not full_name:
            flash('Username, Password, Role, and Full Name are required.', 'warning')
            return render_template('add_user.html', form_data=request.form)
        if role == 'Visitor' and not relationship:
             flash('Relationship is required for Visitor role.', 'warning')
             return render_template('add_user.html', form_data=request.form)

        # DO NOT HASH THE PASSWORD

        conn = get_db_connection()
        if not conn: return redirect(url_for('list_users'))

        cursor = conn.cursor()
        try:
            cursor.execute("SELECT user_id FROM Users WHERE username = %s", (username,))
            if cursor.fetchone():
                flash('Username already exists.', 'danger')
                return render_template('add_user.html', form_data=request.form)

            # Insert the plain password into password_plain column
            sql_user = "INSERT INTO Users (username, password_plain, role, full_name) VALUES (%s, %s, %s, %s)"
            cursor.execute(sql_user, (username, password, role, full_name)) # Use plain password
            user_id = cursor.lastrowid

            if role == 'Visitor':
                 sql_visitor = "INSERT INTO Visitors (user_id, relationship_to_inmate) VALUES (%s, %s)"
                 cursor.execute(sql_visitor, (user_id, relationship))

            conn.commit()
            flash(f'{role} user "{username}" added successfully!', 'success')
            return redirect(url_for('list_users'))

        except mysql.connector.Error as err:
            conn.rollback()
            flash(f"Error adding user: {err}", "danger")
            print(f"Add User DB Error: {err}")
            return render_template('add_user.html', form_data=request.form)
        finally:
            if cursor: cursor.close()
            if conn and conn.is_connected(): conn.close()

    return render_template('add_user.html')

@app.route('/admin/toggle_user/<int:user_id>', methods=['POST'], endpoint='toggle_user_active')
@admin_required
def toggle_user_active(user_id):
    if user_id == session.get('user_id') or user_id == 1: # Assuming user_id 1 is primary admin
         flash("Cannot deactivate the primary admin or yourself.", "warning")
         return redirect(url_for('list_users'))

    conn = get_db_connection()
    if not conn: return redirect(url_for('list_users'))

    cursor = conn.cursor()
    try:
        cursor.execute("SELECT is_active FROM Users WHERE user_id = %s", (user_id,))
        result = cursor.fetchone()
        if not result:
             flash("User not found.", "danger")
             return redirect(url_for('list_users'))

        current_status = result[0]
        new_status = not current_status
        cursor.execute("UPDATE Users SET is_active = %s WHERE user_id = %s", (new_status, user_id))
        conn.commit()
        action = "activated" if new_status else "deactivated"
        flash(f"User successfully {action}.", "success")
    except mysql.connector.Error as err:
        conn.rollback()
        flash(f"Error updating user status: {err}", "danger")
        print(f"Toggle User DB Error: {err}")
    finally:
        if cursor: cursor.close()
        if conn and conn.is_connected(): conn.close()

    return redirect(url_for('list_users'))


# --- Jailor Routes ---
@app.route('/jailor/prisoners', endpoint='list_prisoners')
@jailor_required
def list_prisoners():
    conn = get_db_connection()
    if not conn: return redirect(url_for('dashboard'))
    prisoners = []
    cursor = conn.cursor(dictionary=True) # Ensure cursor is initialized
    try:
        cursor.execute("""
            SELECT prisoner_id, inmate_number, first_name, last_name, cell_location, status
            FROM Prisoners ORDER BY last_name, first_name
        """)
        prisoners = cursor.fetchall()
    except mysql.connector.Error as err:
        flash(f"Error fetching prisoners: {err}", "danger")
        print(f"List Prisoners DB Error: {err}")
    finally:
        if cursor: cursor.close()
        if conn and conn.is_connected(): conn.close()

    return render_template('prisoner_list.html', prisoners=prisoners)

@app.route('/jailor/add_prisoner', methods=['GET', 'POST'], endpoint='add_prisoner')
@jailor_required
def add_prisoner():
    if request.method == 'POST':
        inmate_number = request.form['inmate_number']
        first_name = request.form['first_name']
        last_name = request.form['last_name']
        dob = request.form.get('date_of_birth') or None
        gender = request.form.get('gender') or None
        incarceration_date = request.form['date_of_incarceration']
        offense = request.form['offense_details']
        sentence = request.form.get('sentence_details') or None
        cell = request.form.get('cell_location') or None

        if not inmate_number or not first_name or not last_name or not incarceration_date or not offense:
            flash('Inmate Number, Name, Incarceration Date, and Offense are required.', 'warning')
            return render_template('add_prisoner.html', prisoner=request.form)

        conn = get_db_connection()
        if not conn: return redirect(url_for('list_prisoners'))

        cursor = conn.cursor()
        try:
            cursor.execute("SELECT prisoner_id FROM Prisoners WHERE inmate_number = %s", (inmate_number,))
            if cursor.fetchone():
                flash('Inmate number already exists.', 'danger')
                return render_template('add_prisoner.html', prisoner=request.form)

            sql = """
                INSERT INTO Prisoners (inmate_number, first_name, last_name, date_of_birth, gender,
                                       date_of_incarceration, offense_details, sentence_details, cell_location)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """
            cursor.execute(sql, (inmate_number, first_name, last_name, dob, gender,
                                  incarceration_date, offense, sentence, cell))
            conn.commit()
            flash('Prisoner added successfully!', 'success')
            return redirect(url_for('list_prisoners'))
        except mysql.connector.Error as err:
            conn.rollback()
            flash(f"Error adding prisoner: {err}", "danger")
            print(f"Add Prisoner DB Error: {err}")
            return render_template('add_prisoner.html', prisoner=request.form)
        finally:
            if cursor: cursor.close()
            if conn and conn.is_connected(): conn.close()

    return render_template('add_prisoner.html')

@app.route('/jailor/edit_prisoner/<int:prisoner_id>', methods=['GET', 'POST'], endpoint='edit_prisoner')
@jailor_required
def edit_prisoner(prisoner_id):
    conn = get_db_connection()
    if not conn: return redirect(url_for('list_prisoners'))

    if request.method == 'POST':
        inmate_number = request.form['inmate_number']
        first_name = request.form['first_name']
        last_name = request.form['last_name']
        dob = request.form.get('date_of_birth') or None
        gender = request.form.get('gender') or None
        incarceration_date = request.form['date_of_incarceration']
        offense = request.form['offense_details']
        sentence = request.form.get('sentence_details') or None
        cell = request.form.get('cell_location') or None
        status = request.form['status']

        if not inmate_number or not first_name or not last_name or not incarceration_date or not offense or not status:
             flash('Required fields cannot be empty.', 'warning')
             cursor_get = conn.cursor(dictionary=True)
             cursor_get.execute("SELECT * FROM Prisoners WHERE prisoner_id = %s", (prisoner_id,))
             prisoner_data = cursor_get.fetchone()
             cursor_get.close()
             if not prisoner_data:
                 flash("Prisoner not found.", "danger")
                 if conn and conn.is_connected(): conn.close()
                 return redirect(url_for('list_prisoners'))
             return render_template('edit_prisoner.html', prisoner=prisoner_data)

        cursor = conn.cursor()
        try:
            cursor.execute("SELECT prisoner_id FROM Prisoners WHERE inmate_number = %s AND prisoner_id != %s", (inmate_number, prisoner_id))
            if cursor.fetchone():
                flash('Another prisoner with this Inmate Number already exists.', 'danger')
                cursor_get = conn.cursor(dictionary=True)
                cursor_get.execute("SELECT * FROM Prisoners WHERE prisoner_id = %s", (prisoner_id,))
                prisoner_data = cursor_get.fetchone()
                cursor_get.close()
                cursor.close()
                if conn and conn.is_connected(): conn.close()
                return render_template('edit_prisoner.html', prisoner=prisoner_data)

            sql = """
                UPDATE Prisoners SET
                    inmate_number = %s, first_name = %s, last_name = %s, date_of_birth = %s, gender = %s,
                    date_of_incarceration = %s, offense_details = %s, sentence_details = %s,
                    cell_location = %s, status = %s
                WHERE prisoner_id = %s
            """
            cursor.execute(sql, (inmate_number, first_name, last_name, dob, gender,
                                  incarceration_date, offense, sentence, cell, status, prisoner_id))
            conn.commit()
            flash('Prisoner details updated successfully!', 'success')
            return redirect(url_for('list_prisoners'))
        except mysql.connector.Error as err:
            conn.rollback()
            flash(f"Error updating prisoner: {err}", "danger")
            print(f"Edit Prisoner DB Error: {err}")
            cursor_get = conn.cursor(dictionary=True)
            cursor_get.execute("SELECT * FROM Prisoners WHERE prisoner_id = %s", (prisoner_id,))
            prisoner_data = cursor_get.fetchone()
            cursor_get.close()
            return render_template('edit_prisoner.html', prisoner=prisoner_data)
        finally:
            if cursor: cursor.close()
            if conn and conn.is_connected(): conn.close()

    else: # GET request
        cursor = conn.cursor(dictionary=True)
        prisoner = None
        try:
            cursor.execute("SELECT * FROM Prisoners WHERE prisoner_id = %s", (prisoner_id,))
            prisoner = cursor.fetchone()
            if not prisoner:
                flash("Prisoner not found.", "danger")
                return redirect(url_for('list_prisoners'))
            if prisoner.get('date_of_birth'):
                 prisoner['date_of_birth'] = prisoner['date_of_birth'].isoformat()
            if prisoner.get('date_of_incarceration'):
                 prisoner['date_of_incarceration'] = prisoner['date_of_incarceration'].isoformat()
        except mysql.connector.Error as err:
            flash(f"Error fetching prisoner details: {err}", "danger")
            print(f"Edit Prisoner GET DB Error: {err}")
            return redirect(url_for('list_prisoners'))
        finally:
            if cursor: cursor.close()
            if conn and conn.is_connected(): conn.close()
        return render_template('edit_prisoner.html', prisoner=prisoner)

# --- Visitor Routes ---
@app.route('/visitor/request_visit', methods=['GET', 'POST'], endpoint='request_visit')
@visitor_required
def request_visit():
    conn = get_db_connection()
    if not conn: return redirect(url_for('dashboard'))

    prisoners = []
    cursor_prisoners = conn.cursor(dictionary=True)
    try:
        cursor_prisoners.execute("SELECT prisoner_id, inmate_number, first_name, last_name FROM Prisoners WHERE status = 'Active' ORDER BY last_name")
        prisoners = cursor_prisoners.fetchall()
    except mysql.connector.Error as err:
        flash(f"Error fetching prisoners list: {err}", "danger")
        print(f"Request Visit GET DB Error: {err}")
    finally:
        if cursor_prisoners: cursor_prisoners.close()

    if request.method == 'POST':
        prisoner_id = request.form.get('prisoner_id')
        requested_datetime_str = request.form.get('requested_datetime')

        if not prisoner_id or not requested_datetime_str:
            flash('Prisoner selection and requested date/time are required.', 'warning')
            if conn and conn.is_connected(): conn.close()
            return render_template('request_visit.html', prisoners=prisoners)

        cursor = conn.cursor() # Re-open cursor for this operation if needed, or use existing conn
        try:
            requested_dt_for_db = requested_datetime_str.replace('T', ' ') + ':00'
            sql = """
                INSERT INTO Visits (visitor_user_id, prisoner_id, requested_datetime, status)
                VALUES (%s, %s, %s, 'Pending')
            """
            cursor.execute(sql, (session['user_id'], prisoner_id, requested_dt_for_db))
            conn.commit()
            flash('Visit request submitted successfully! Awaiting approval.', 'success')
            return redirect(url_for('my_visits'))
        except (ValueError, mysql.connector.Error) as err:
            conn.rollback()
            if isinstance(err, ValueError):
                 flash('Invalid date/time format provided.', 'danger')
            else:
                flash(f"Error submitting visit request: {err}", "danger")
                print(f"Request Visit DB Error: {err}")
            return render_template('request_visit.html', prisoners=prisoners)
        finally:
            if cursor: cursor.close()
            if conn and conn.is_connected(): conn.close() # Close connection after POST
    else: # GET Request
        if conn and conn.is_connected(): conn.close() # Close connection if it was only for fetching prisoners

    return render_template('request_visit.html', prisoners=prisoners)

@app.route('/visitor/my_visits', endpoint='my_visits')
@visitor_required
def my_visits():
    conn = get_db_connection()
    if not conn: return redirect(url_for('dashboard'))
    visits = []
    cursor = conn.cursor(dictionary=True) # Ensure cursor is initialized
    try:
        sql = """
            SELECT v.visit_id, p.first_name, p.last_name, p.inmate_number,
                   v.requested_datetime, v.scheduled_datetime, v.status, v.rejection_reason
            FROM Visits v
            JOIN Prisoners p ON v.prisoner_id = p.prisoner_id
            WHERE v.visitor_user_id = %s
            ORDER BY v.created_at DESC
        """
        cursor.execute(sql, (session['user_id'],))
        visits = cursor.fetchall()
    except mysql.connector.Error as err:
        flash(f"Error fetching your visits: {err}", "danger")
        print(f"My Visits DB Error: {err}")
    finally:
        if cursor: cursor.close()
        if conn and conn.is_connected(): conn.close()

    return render_template('my_visits.html', visits=visits)

# --- Jailor Visit Management ---
@app.route('/jailor/visits', endpoint='manage_visits')
@jailor_required
def manage_visits():
    conn = get_db_connection()
    if not conn: return redirect(url_for('dashboard'))
    visits = []
    cursor = conn.cursor(dictionary=True) # Ensure cursor is initialized
    try:
        sql = """
            SELECT v.visit_id,
                   p.first_name AS p_fname, p.last_name AS p_lname, p.inmate_number,
                   u.full_name AS visitor_name, u.username AS visitor_username,
                   v.requested_datetime, v.scheduled_datetime, v.status
            FROM Visits v
            JOIN Prisoners p ON v.prisoner_id = p.prisoner_id
            JOIN Users u ON v.visitor_user_id = u.user_id
            ORDER BY CASE v.status
                        WHEN 'Pending' THEN 1
                        WHEN 'Approved' THEN 2
                        ELSE 3
                     END, v.requested_datetime ASC
        """
        cursor.execute(sql)
        visits = cursor.fetchall()
    except mysql.connector.Error as err:
        flash(f"Error fetching visit requests: {err}", "danger")
        print(f"Manage Visits DB Error: {err}")
    finally:
        if cursor: cursor.close()
        if conn and conn.is_connected(): conn.close()

    return render_template('manage_visits.html', visits=visits)

@app.route('/jailor/process_visit/<int:visit_id>', methods=['POST'], endpoint='process_visit')
@jailor_required
def process_visit(visit_id):
    conn = get_db_connection()
    if not conn: return redirect(url_for('manage_visits'))

    action = request.form.get('action')
    scheduled_datetime_str = request.form.get('scheduled_datetime')
    rejection_reason = request.form.get('rejection_reason')
    cursor = conn.cursor()

    try:
        cursor.execute("SELECT status FROM Visits WHERE visit_id = %s", (visit_id,))
        result = cursor.fetchone()
        if not result:
            flash("Visit request not found.", "danger")
            return redirect(url_for('manage_visits'))
        if result[0] != 'Pending':
            flash("This visit request has already been processed.", "warning")
            return redirect(url_for('manage_visits'))

        if action == 'approve':
            if not scheduled_datetime_str:
                flash('Scheduled date/time is required for approval.', 'warning')
                return redirect(url_for('manage_visits'))
            scheduled_dt_for_db = scheduled_datetime_str.replace('T', ' ') + ':00'
            sql_approve = """
                UPDATE Visits SET status = 'Approved', scheduled_datetime = %s,
                       approved_by_user_id = %s, rejection_reason = NULL
                WHERE visit_id = %s
            """
            cursor.execute(sql_approve, (scheduled_dt_for_db, session['user_id'], visit_id))
            conn.commit()
            flash('Visit approved and scheduled successfully!', 'success')

        elif action == 'reject':
            if not rejection_reason:
                flash('Rejection reason is required.', 'warning')
                return redirect(url_for('manage_visits'))
            sql_reject = """
                UPDATE Visits SET status = 'Rejected', rejection_reason = %s,
                       scheduled_datetime = NULL, approved_by_user_id = %s
                WHERE visit_id = %s
            """
            cursor.execute(sql_reject, (rejection_reason, session['user_id'], visit_id))
            conn.commit()
            flash('Visit rejected successfully.', 'success')
        else:
            flash('Invalid action specified.', 'danger')

    except (ValueError, mysql.connector.Error) as err:
        conn.rollback()
        if isinstance(err, ValueError):
            flash('Invalid date/time format for scheduling.', 'danger')
        else:
            flash(f"Error processing visit request: {err}", "danger")
            print(f"Process Visit DB Error: {err}")
    finally:
        if cursor: cursor.close()
        if conn and conn.is_connected(): conn.close()

    return redirect(url_for('manage_visits'))
# Add these imports if not already present

# ... (your existing app.py code) ...

# --- Report Routes (Example for Jailor) ---
@app.route('/jailor/reports', endpoint='generate_report_page')
@jailor_required
def generate_report_page():
    return render_template('generate_reports.html') # The new page created above

@app.route('/jailor/reports/inmate_roster', endpoint='report_inmate_roster')
@jailor_required
def report_inmate_roster():
    report_format = request.args.get('format', 'html').lower() # Get format from query param
    conn = get_db_connection()
    if not conn: return "Database connection failed for report.", 500
    
    prisoners = []
    cursor = conn.cursor(dictionary=True)
    try:
        # Fetch relevant data for the roster
        sql = """
            SELECT inmate_number, first_name, last_name, gender, date_of_incarceration, 
                   offense_details, cell_location, status
            FROM Prisoners 
            WHERE status = 'Active' OR status = 'Transferred' -- Or whatever criteria you need
            ORDER BY last_name, first_name
        """
        cursor.execute(sql)
        prisoners = cursor.fetchall()
    except mysql.connector.Error as err:
        flash(f"Error generating roster: {err}", "danger")
        print(f"Roster Report DB Error: {err}")
        # Handle error appropriately, maybe redirect back or show error template
        return "Error generating report.", 500
    finally:
        if cursor: cursor.close()
        if conn and conn.is_connected(): conn.close()

    if report_format == 'csv':
        si = StringIO()
        cw = csv.writer(si)
        # Write header
        if prisoners:
            cw.writerow(prisoners[0].keys()) # Use keys from the first dictionary
            for prisoner_data in prisoners:
                cw.writerow(prisoner_data.values())
        else:
            cw.writerow(['No active inmates found.'])
        
        output = si.getvalue()
        return Response(
            output,
            mimetype="text/csv",
            headers={"Content-disposition":
                     "attachment; filename=inmate_roster.csv"})
    else: # Default to HTML
        # You'll need a new template for this: templates/reports/inmate_roster_report.html
        return render_template('reports/inmate_roster_report.html', prisoners=prisoners, report_title="Current Inmate Roster")


@app.route('/jailor/reports/visit_log', methods=['POST'], endpoint='report_visit_log')
@jailor_required
def report_visit_log():
    start_date_str = request.form.get('start_date')
    end_date_str = request.form.get('end_date')
    status_filter = request.form.get('status')
    report_format = request.form.get('report_format', 'html').lower()

    if not start_date_str or not end_date_str:
        flash("Start date and end date are required for visit log.", "warning")
        return redirect(url_for('generate_report_page'))

    # Basic date validation (add more robust validation)
    try:
        start_date = datetime.datetime.strptime(start_date_str, '%Y-%m-%d').date()
        end_date = datetime.datetime.strptime(end_date_str, '%Y-%m-%d').date()
    except ValueError:
        flash("Invalid date format. Please use YYYY-MM-DD.", "danger")
        return redirect(url_for('generate_report_page'))

    conn = get_db_connection()
    if not conn: return "Database connection failed for report.", 500
    
    visits = []
    cursor = conn.cursor(dictionary=True)
    try:
        params = [start_date, end_date]
        sql = """
            SELECT v.visit_id, 
                   CONCAT(p.first_name, ' ', p.last_name) AS prisoner_name, p.inmate_number,
                   u.full_name AS visitor_name,
                   v.requested_datetime, v.scheduled_datetime, v.status, v.rejection_reason
            FROM Visits v
            JOIN Prisoners p ON v.prisoner_id = p.prisoner_id
            JOIN Users u ON v.visitor_user_id = u.user_id
            WHERE DATE(v.requested_datetime) BETWEEN %s AND %s
        """
        if status_filter:
            sql += " AND v.status = %s"
            params.append(status_filter)
        sql += " ORDER BY v.requested_datetime ASC"
        
        cursor.execute(sql, tuple(params))
        visits = cursor.fetchall()
    except mysql.connector.Error as err:
        flash(f"Error generating visit log: {err}", "danger")
        print(f"Visit Log DB Error: {err}")
        return "Error generating report.", 500
    finally:
        if cursor: cursor.close()
        if conn and conn.is_connected(): conn.close()

    if report_format == 'csv':
        si = StringIO()
        cw = csv.writer(si)
        if visits:
            cw.writerow(visits[0].keys())
            for visit_data in visits:
                # Handle datetime objects for CSV to make them strings
                row = []
                for key, value in visit_data.items():
                    if isinstance(value, datetime.datetime):
                        row.append(value.strftime('%Y-%m-%d %H:%M:%S'))
                    elif isinstance(value, datetime.date):
                        row.append(value.strftime('%Y-%m-%d'))
                    else:
                        row.append(value)
                cw.writerow(row)
        else:
            cw.writerow(['No visits found for the selected criteria.'])
        output = si.getvalue()
        return Response(
            output,
            mimetype="text/csv",
            headers={"Content-disposition":
                     f"attachment; filename=visit_log_{start_date_str}_to_{end_date_str}.csv"})
    else: # HTML
        # You'll need a template: templates/reports/visit_log_report.html
        return render_template('reports/visit_log_report.html', 
                               visits=visits, 
                               report_title=f"Visit Log ({start_date_str} to {end_date_str})",
                               start_date=start_date_str, end_date=end_date_str, status_filter=status_filter)

# --- Main Execution ---
if __name__ == '__main__':
    try:
        temp_conn = mysql.connector.connect(user=DB_CONFIG['user'], password=DB_CONFIG['password'], host=DB_CONFIG['host'], database=DB_CONFIG['database'])
        temp_conn.close()
        print(f"Database '{DB_CONFIG['database']}' connection successful on startup.")
    except mysql.connector.Error as err:
        print(f"CRITICAL STARTUP WARNING: Could not connect to database '{DB_CONFIG['database']}': {err}")
        print("Ensure MySQL server is running, credentials in db_config.py are correct, and the database exists.")
        print("The application might not function correctly without a database connection.")

    app.run(host='0.0.0.0', port=5000, debug=True)