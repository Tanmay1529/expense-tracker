import csv
import io
import os
import secrets

from flask import Flask, render_template, request, url_for, flash, redirect, Response
from flask_sqlalchemy import SQLAlchemy
from flask_login import (
    LoginManager,
    UserMixin,
    login_user,
    logout_user,
    login_required,
    current_user,
)
from datetime import date, datetime

app = Flask(__name__)

app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///expenses.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
# SECRET_KEY signs the session cookie — override it via an environment variable
# in production so it isn't the same hardcoded value in every deployment.
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'my-secret-key')
db = SQLAlchemy(app)

# --- Single-user login -------------------------------------------------
# This app is built for one person. Instead of a full user table, the
# credentials live in environment variables and there's exactly one
# logical "user" (id "1"). Set APP_USERNAME / APP_PASSWORD on whatever
# host you deploy to — do not leave the defaults below in production.
APP_USERNAME = os.environ.get('APP_USERNAME', 'tmaddy1507@gmail.com')
APP_PASSWORD = os.environ.get('APP_PASSWORD', 'ExpenseTracker26@_')

login_manager = LoginManager(app)
login_manager.login_view = 'login'
login_manager.login_message = "Please log in to continue."
login_manager.login_message_category = "error"


class SingleUser(UserMixin):
    id = "1"


@login_manager.user_loader
def load_user(user_id):
    if user_id == SingleUser.id:
        return SingleUser()
    return None


class Expense(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    description = db.Column(db.String(120), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    category = db.Column(db.String(50), nullable=False)
    date = db.Column(db.Date, nullable=False, default=date.today)


with app.app_context():
    db.create_all()

CATEGORIES = ['Food', 'Transport', 'Rent', 'Utilities', 'Health']


def get_filtered_expenses():
    """Apply start_date / end_date / category filters from the query string."""
    query = Expense.query

    start_date = (request.args.get("start_date") or "").strip()
    end_date = (request.args.get("end_date") or "").strip()
    category = (request.args.get("category") or "").strip()

    if start_date:
        try:
            query = query.filter(Expense.date >= datetime.strptime(start_date, "%Y-%m-%d").date())
        except ValueError:
            pass

    if end_date:
        try:
            query = query.filter(Expense.date <= datetime.strptime(end_date, "%Y-%m-%d").date())
        except ValueError:
            pass

    if category:
        query = query.filter(Expense.category == category)

    return query.order_by(Expense.date.desc(), Expense.id.desc()).all()


@app.route("/login", methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("index"))

    if request.method == 'POST':
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""

        valid = secrets.compare_digest(username, APP_USERNAME) and secrets.compare_digest(password, APP_PASSWORD)

        if valid:
            login_user(SingleUser(), remember=True)
            flash("Welcome back", "success")
            next_url = request.args.get("next")
            return redirect(next_url or url_for("index"))

        flash("Invalid username or password", "error")

    return render_template("login.html")


@app.route("/logout")
@login_required
def logout():
    logout_user()
    flash("Logged out", "success")
    return redirect(url_for("login"))


@app.route("/")
@login_required
def index():
    expenses = get_filtered_expenses()

    expenses_json = [
        {
            "date": e.date.strftime("%d-%m-%Y"),
            "category": e.category,
            "amount": e.amount,
        }
        for e in expenses
    ]

    return render_template(
        "index.html",
        expenses=expenses,
        categories=CATEGORIES,
        expenses_json=expenses_json,
    )


@app.route("/add", methods=['POST'])
@login_required
def add():
    description = (request.form.get("description") or "").strip()
    amount_str = (request.form.get("amount") or "").strip()
    category = (request.form.get("category") or "").strip()
    date_str = (request.form.get("date") or "").strip()

    if not description or not amount_str or not category:
        flash("Please fill description, amount and category", "error")
        return redirect(url_for("index"))

    try:
        amount = float(amount_str)
        if amount <= 0:
            raise ValueError
    except ValueError:
        flash("Amount must be a positive number", "error")
        return redirect(url_for("index"))

    try:
        d = datetime.strptime(date_str, "%Y-%m-%d").date() if date_str else date.today()
    except ValueError:
        d = date.today()

    e = Expense(description=description, amount=amount, category=category, date=d)
    db.session.add(e)
    db.session.commit()

    flash("Expense added", "add")
    return redirect(url_for("index"))


@app.route('/delete/<int:expense_id>', methods=['POST'])
@login_required
def delete(expense_id):
    e = Expense.query.get_or_404(expense_id)
    db.session.delete(e)
    db.session.commit()
    flash("Expense deleted", "delete")
    return redirect(url_for("index"))


@app.route('/edit/<int:expense_id>', methods=['POST'])
@login_required
def edit(expense_id):
    e = Expense.query.get_or_404(expense_id)

    description = (request.form.get("description") or "").strip()
    amount_str = (request.form.get("amount") or "").strip()
    category = (request.form.get("category") or "").strip()
    date_str = (request.form.get("date") or "").strip()

    if not description or not amount_str or not category:
        flash("Please fill description, amount and category", "error")
        return redirect(url_for("index"))

    try:
        amount = float(amount_str)
        if amount <= 0:
            raise ValueError
    except ValueError:
        flash("Amount must be a positive number", "error")
        return redirect(url_for("index"))

    try:
        d = datetime.strptime(date_str, "%Y-%m-%d").date() if date_str else e.date
    except ValueError:
        d = e.date

    e.description = description
    e.amount = amount
    e.category = category
    e.date = d
    db.session.commit()

    flash("Expense updated", "edit")
    return redirect(url_for("index"))


@app.route("/export")
@login_required
def export_csv():
    expenses = get_filtered_expenses()

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["Date", "Description", "Category", "Amount"])
    for e in expenses:
        writer.writerow([e.date.strftime("%d-%m-%Y"), e.description, e.category, f"{e.amount:.2f}"])

    csv_data = buffer.getvalue()
    buffer.close()

    return Response(
        csv_data,
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=expenses.csv"},
    )


if __name__ == '__main__':
    app.run(debug=True, port=1515)