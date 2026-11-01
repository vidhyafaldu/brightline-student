# Brightline – Student Project & Internship Assistance Platform

Brightline is a web-based platform designed to help students explore digital project solutions and receive project assistance. The platform provides a user-friendly interface where students can register, log in, submit project requests, and track their request status.

The application includes an administrative dashboard for managing student requests, verifying payments manually, and delivering completed projects through download files or links.

## 🚀 Features

- Modern and responsive user interface
- Student registration and login
- Secure authentication
- Student dashboard and project request management
- Project request status tracking
- Admin dashboard for managing requests
- Manual payment reference submission and verification
- Project delivery through ZIP files or external links
- Project download functionality for eligible requests
- Contact and informational pages
- Responsive layout for desktop, tablet, and mobile
- Database integration for storing application data

## 🛠️ Services

Brightline focuses on student project assistance and technical learning, including:

- Web Development
- Python Projects
- PHP and MySQL Projects
- Database Management
- Cloud Computing Projects
- Technical Guidance
- Academic Project Support
- Internship and Portfolio Assistance

## 👥 User Roles

### Student
- Register and log in
- Browse the website
- Submit project requests
- View request status
- Submit payment details or references
- Access project files or links when delivery requirements are met

### Administrator
- Access the administrative dashboard
- Review student project requests
- View relevant student contact information
- Verify submitted payment references manually
- Update request statuses
- Upload project ZIP files or provide delivery links
- Mark eligible requests as delivered

## 🔄 Project Workflow

1. A student visits the website.
2. The student registers or logs in.
3. The student submits a project request.
4. The administrator reviews the request.
5. The student follows the displayed payment instructions, if applicable.
6. The administrator manually verifies the payment reference.
7. The administrator uploads the project ZIP file or provides a delivery link.
8. The student accesses the delivered project through the website.

**Note:** Payment verification is handled manually. The application does not imply automatic payment processing unless a payment gateway is integrated separately.

## 💻 Technologies Used

### Frontend
- HTML5
- CSS3
- JavaScript
- Responsive Web Design

### Backend
- Python
- Flask
- Flask-SQLAlchemy
- Flask-Login
- Flask-WTF

### Database
- MySQL
- PyMySQL

### Development Tools
- Visual Studio Code
- XAMPP
- phpMyAdmin
- Git
- GitHub

## 📁 Project Structure

The structure below is illustrative. Your actual files and folders may differ.

```text
brightline-website/
│
├── app.py
├── app_backup.py
├── requirements.txt
├── .env
├── .gitignore
│
├── templates/
│   ├── login.html
│   ├── register.html
│   ├── dashboard.html
│   └── my_requests.html
│
├── static/
│   ├── css/
│   ├── js/
│   └── images/
│
├── uploads/
│   └── projects/
│
├── index.html
├── about.html
├── contact.html
├── faq.html
├── products.html
├── projects.html
├── services.html
├── testimonials.html
│
├── script.js
├── style.css
└── README.md
```

**Important:** This is a representative structure, not a verified listing of every file in the repository. Update it to match the final project structure.

## ⚙️ Prerequisites

Install the following before running the application:

- Python
- pip
- MySQL
- XAMPP (for a local MySQL development environment)
- Git
- Visual Studio Code (recommended)

## 🚀 Getting Started

### 1. Clone the repository

Replace `YOUR-USERNAME` with your GitHub username.

```bash
git clone https://github.com/YOUR-USERNAME/brightline-website.git
cd brightline-website
```

Repository access is required. If the repository is private, authenticate with an account that has permission to access it.

### 2. Create a virtual environment

On Windows:

```powershell
py -m venv venv
```

Activate it:

```powershell
.\venv\Scripts\Activate.ps1
```

If PowerShell blocks script execution, use Command Prompt:

```cmd
venv\Scripts\activate.bat
```

### 3. Install dependencies

```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 4. Configure environment variables

Create a local `.env` file using the environment-variable names expected by `app.py`.

Example:

```env
SECRET_KEY=replace_with_a_long_random_secret
DATABASE_URL=mysql+pymysql://USERNAME:PASSWORD@HOST:3306/DATABASE_NAME
```

Replace the example values with your actual local database configuration. If the application uses different variable names, follow the existing `app.py` configuration.

**Security:** Never commit `.env` or publish database passwords, secret keys, API keys, or other credentials.

### 5. Configure the MySQL database

1. Start MySQL using XAMPP or your installed MySQL server.
2. Open phpMyAdmin.
3. Create the database required by your application.
4. Configure the database connection in `.env`.
5. Initialize or migrate the database schema using the application's existing database setup.

The database name and schema must match the configuration expected by `app.py`.

### 6. Run the application

```bash
python app.py
```

Open the local address displayed by Flask in your terminal, commonly:

```text
http://127.0.0.1:5000
```

The exact address and port depend on your application configuration.

## 🌐 Deployment

To make Brightline accessible online:

1. Keep the GitHub repository private.
2. Choose a hosting provider that supports Python/Flask.
3. Configure the production environment variables.
4. Set up a compatible, persistent MySQL database.
5. Configure file storage for delivered ZIP files.
6. Set the production start command according to the hosting provider.
7. Configure HTTPS and test the application after deployment.

**Important deployment considerations:**

- Do not rely on temporary local storage for important project files.
- Keep database credentials and secret keys out of source control.
- Use a strong production secret key.
- Configure secure session cookies and appropriate access controls.
- Restrict administrative routes to authorized administrators.
- Back up the database and important delivered files.
- Test registration, login, payment verification, and project delivery before publishing.

A private GitHub repository protects source-code visibility, but the deployed website can still be publicly accessible.

## 🔐 Security and Privacy

- Passwords should be stored using secure password hashing.
- Administrative routes should require authorization.
- Student information should be accessible only to authorized users.
- Environment variables should be used for secrets and database credentials.
- File uploads should be validated and restricted to permitted file types.
- Production deployments should use HTTPS.
- Database access should be restricted to trusted services.

## 🎯 Project Purpose

Brightline is developed as a student-oriented web application to demonstrate practical skills in full-stack development, database integration, authentication, administrative workflows, and deployment.

It also provides a foundation for building a platform for student project assistance and internship-related support.

## 🔮 Future Improvements

- Online payment gateway integration
- Email notifications
- Improved project search and filtering
- Enhanced student dashboard
- Project progress tracking
- Cloud-based file storage
- Automated database backups
- Improved audit logs
- SEO and performance improvements
- Additional deployment and monitoring tools

## 👩‍💻 Author

**Vidya Faldu**

- GitHub: https://github.com/vidhyafaldu
- Portfolio: https://vidhyafaldu.github.io

## 📄 License

This project is intended for learning, portfolio development, and educational purposes.

A specific open-source license should be added if you intend to permit others to reuse, modify, or distribute the source code.