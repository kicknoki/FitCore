"""Схема Microsoft SQL Server (SQLite сохранена только для архивных автотестов).

Сгенерировать файл для SQL Server Management Studio:  python -m fitcore.schema > schema_mssql.sql
"""

TABLES = ["users", "clients", "notes", "plans", "trainers", "memberships", "freezes", "requests", "fines", "expenses", "shifts", "lockers", "visits",
          "sessions", "products", "sales", "files", "history", "settings"]

# Миграция уже существующей базы: (таблица, колонка, тип MSSQL, тип SQLite)
MIGRATIONS = [
    ("plans", "free_reissues", "INT NOT NULL DEFAULT 0", "INTEGER NOT NULL DEFAULT 0"),
    ("plans", "freeze_price", "INT NOT NULL DEFAULT 500", "INTEGER NOT NULL DEFAULT 500"),
    ("plans", "reissue_price", "INT NOT NULL DEFAULT 3000", "INTEGER NOT NULL DEFAULT 3000"),
    ("memberships", "bonus_freeze", "INT NOT NULL DEFAULT 0", "INTEGER NOT NULL DEFAULT 0"),
    ("memberships", "bonus_reissues", "INT NOT NULL DEFAULT 0", "INTEGER NOT NULL DEFAULT 0"),
    ("memberships", "reissues_used", "INT NOT NULL DEFAULT 0", "INTEGER NOT NULL DEFAULT 0"),
    ("plans", "activate_days", "INT NOT NULL DEFAULT 30", "INTEGER NOT NULL DEFAULT 30"),
    ("memberships", "activation", "VARCHAR(16) NOT NULL DEFAULT 'fixed'", "TEXT NOT NULL DEFAULT 'fixed'"),
    ("memberships", "activated", "DATE NULL", "TEXT"),
    ("memberships", "activate_by", "DATE NULL", "TEXT"),
]

# ---------------- Microsoft SQL Server ----------------
MSSQL = """
IF OBJECT_ID(N'dbo.users', N'U') IS NULL CREATE TABLE dbo.users(
  id INT IDENTITY(1,1) PRIMARY KEY, name NVARCHAR(100) NOT NULL, email NVARCHAR(200) NOT NULL UNIQUE,
  salt VARCHAR(64) NOT NULL, pw_hash VARCHAR(128) NOT NULL, role VARCHAR(20) NOT NULL DEFAULT 'admin',
  active INT NOT NULL DEFAULT 1, created DATETIME2(0) NOT NULL)
GO
IF OBJECT_ID(N'dbo.clients', N'U') IS NULL CREATE TABLE dbo.clients(
  id INT IDENTITY(1,1) PRIMARY KEY, fio NVARCHAR(150) NOT NULL, phone NVARCHAR(30) NOT NULL,
  gender NVARCHAR(1) NOT NULL DEFAULT N'М', created DATETIME2(0) NOT NULL)
GO
IF OBJECT_ID(N'dbo.notes', N'U') IS NULL CREATE TABLE dbo.notes(
  id INT IDENTITY(1,1) PRIMARY KEY, client_id INT NOT NULL REFERENCES dbo.clients(id) ON DELETE CASCADE,
  [text] NVARCHAR(1000) NOT NULL, author NVARCHAR(100), created DATETIME2(0))
GO
IF OBJECT_ID(N'dbo.plans', N'U') IS NULL CREATE TABLE dbo.plans(
  id INT IDENTITY(1,1) PRIMARY KEY, name NVARCHAR(100) NOT NULL, days INT NOT NULL, visits INT NOT NULL DEFAULT 0,
  price INT NOT NULL, with_trainer INT NOT NULL DEFAULT 0, freeze_days INT NOT NULL DEFAULT 0,
  time_limit NVARCHAR(100) NULL, free_reissues INT NOT NULL DEFAULT 0,
  freeze_price INT NOT NULL DEFAULT 500, reissue_price INT NOT NULL DEFAULT 3000,
  activate_days INT NOT NULL DEFAULT 30)
GO
IF OBJECT_ID(N'dbo.trainers', N'U') IS NULL CREATE TABLE dbo.trainers(
  id INT IDENTITY(1,1) PRIMARY KEY, fio NVARCHAR(150) NOT NULL, phone NVARCHAR(30) NULL, specialty NVARCHAR(300) NULL,
  work_days VARCHAR(7) NOT NULL DEFAULT '1111100', work_from VARCHAR(5) NOT NULL DEFAULT '09:00',
  work_to VARCHAR(5) NOT NULL DEFAULT '18:00', active INT NOT NULL DEFAULT 1,
  gender NVARCHAR(1) NOT NULL DEFAULT N'М', experience INT NOT NULL DEFAULT 0,
  education NVARCHAR(1000) NULL, achievements NVARCHAR(1000) NULL)
GO
IF OBJECT_ID(N'dbo.memberships', N'U') IS NULL CREATE TABLE dbo.memberships(
  id INT IDENTITY(1,1) PRIMARY KEY, client_id INT NOT NULL REFERENCES dbo.clients(id) ON DELETE CASCADE,
  plan_id INT NOT NULL REFERENCES dbo.plans(id), trainer_id INT NULL REFERENCES dbo.trainers(id),
  start DATE NOT NULL, [end] DATE NOT NULL, price INT NOT NULL, pay VARCHAR(10) NOT NULL DEFAULT 'card',
  cash INT NOT NULL DEFAULT 0, card INT NOT NULL DEFAULT 0, created DATETIME2(0) NOT NULL, created_by NVARCHAR(100),
  hidden INT NOT NULL DEFAULT 0, closed_reason NVARCHAR(200) NULL, contract_signed INT NOT NULL DEFAULT 0,
  contract_date DATE NULL, bonus_freeze INT NOT NULL DEFAULT 0, bonus_reissues INT NOT NULL DEFAULT 0,
  reissues_used INT NOT NULL DEFAULT 0, activation VARCHAR(16) NOT NULL DEFAULT 'fixed', activated DATE NULL,
  activate_by DATE NULL)
GO
IF OBJECT_ID(N'dbo.freezes', N'U') IS NULL CREATE TABLE dbo.freezes(
  id INT IDENTITY(1,1) PRIMARY KEY, membership_id INT NOT NULL REFERENCES dbo.memberships(id) ON DELETE CASCADE,
  date_from DATE NOT NULL, date_to DATE NOT NULL, days INT NOT NULL, free_days INT NOT NULL DEFAULT 0,
  paid_days INT NOT NULL DEFAULT 0, amount INT NOT NULL DEFAULT 0, pay VARCHAR(10) NOT NULL DEFAULT 'cash',
  cash INT NOT NULL DEFAULT 0, card INT NOT NULL DEFAULT 0, created DATETIME2(0) NOT NULL, created_by NVARCHAR(100))
GO
IF OBJECT_ID(N'dbo.requests', N'U') IS NULL CREATE TABLE dbo.requests(
  id INT IDENTITY(1,1) PRIMARY KEY, kind VARCHAR(10) NOT NULL, membership_id INT NOT NULL, client_id INT NOT NULL,
  requested_by NVARCHAR(200), reason NVARCHAR(500), payload NVARCHAR(MAX), status VARCHAR(10) NOT NULL DEFAULT 'new',
  created DATETIME2(0) NOT NULL, resolved_by NVARCHAR(200) NULL, resolved_at DATETIME2(0) NULL, comment NVARCHAR(500) NULL)
GO
IF OBJECT_ID(N'dbo.fines', N'U') IS NULL CREATE TABLE dbo.fines(
  id INT IDENTITY(1,1) PRIMARY KEY, ts DATETIME2(0) NOT NULL, client_id INT NULL, reason NVARCHAR(300) NOT NULL,
  amount INT NOT NULL, pay VARCHAR(10) NOT NULL, cash INT NOT NULL DEFAULT 0, card INT NOT NULL DEFAULT 0, admin NVARCHAR(100))
GO
IF OBJECT_ID(N'dbo.expenses', N'U') IS NULL CREATE TABLE dbo.expenses(
  id INT IDENTITY(1,1) PRIMARY KEY, ts DATETIME2(0) NOT NULL, category NVARCHAR(50) NOT NULL, comment NVARCHAR(300),
  amount INT NOT NULL, pay VARCHAR(10) NOT NULL, admin NVARCHAR(100))
GO
IF OBJECT_ID(N'dbo.shifts', N'U') IS NULL CREATE TABLE dbo.shifts(
  id INT IDENTITY(1,1) PRIMARY KEY, [day] DATE NOT NULL, closed_at DATETIME2(0) NOT NULL, closed_by NVARCHAR(200),
  cash_expected INT NOT NULL, cash_counted INT NOT NULL, diff INT NOT NULL, comment NVARCHAR(300))
GO
IF OBJECT_ID(N'dbo.lockers', N'U') IS NULL CREATE TABLE dbo.lockers(
  id INT IDENTITY(1,1) PRIMARY KEY, num INT NOT NULL UNIQUE, zone NVARCHAR(1) NOT NULL, broken INT NOT NULL DEFAULT 0)
GO
IF OBJECT_ID(N'dbo.visits', N'U') IS NULL CREATE TABLE dbo.visits(
  id INT IDENTITY(1,1) PRIMARY KEY, client_id INT NOT NULL REFERENCES dbo.clients(id) ON DELETE CASCADE,
  t_in DATETIME2(0) NOT NULL, t_out DATETIME2(0) NULL, admin NVARCHAR(100),
  locker_id INT NULL REFERENCES dbo.lockers(id) ON DELETE SET NULL)
GO
IF OBJECT_ID(N'dbo.sessions', N'U') IS NULL CREATE TABLE dbo.sessions(
  id INT IDENTITY(1,1) PRIMARY KEY, trainer_id INT NOT NULL REFERENCES dbo.trainers(id) ON DELETE CASCADE,
  client_id INT NOT NULL REFERENCES dbo.clients(id), [day] DATE NOT NULL, t_from VARCHAR(5) NOT NULL, t_to VARCHAR(5) NOT NULL)
GO
IF OBJECT_ID(N'dbo.products', N'U') IS NULL CREATE TABLE dbo.products(
  id INT IDENTITY(1,1) PRIMARY KEY, name NVARCHAR(100) NOT NULL UNIQUE, price INT NOT NULL)
GO
IF OBJECT_ID(N'dbo.sales', N'U') IS NULL CREATE TABLE dbo.sales(
  id INT IDENTITY(1,1) PRIMARY KEY, ts DATETIME2(0) NOT NULL, product NVARCHAR(100) NOT NULL, qty INT NOT NULL,
  amount INT NOT NULL, pay VARCHAR(10) NOT NULL, cash INT NOT NULL DEFAULT 0, card INT NOT NULL DEFAULT 0, admin NVARCHAR(100))
GO
IF OBJECT_ID(N'dbo.files', N'U') IS NULL CREATE TABLE dbo.files(
  id INT IDENTITY(1,1) PRIMARY KEY, owner_type VARCHAR(20) NOT NULL, owner_id INT NOT NULL, name NVARCHAR(200),
  mime VARCHAR(50), data VARBINARY(MAX) NOT NULL, created DATETIME2(0) NOT NULL)
GO
IF OBJECT_ID(N'dbo.history', N'U') IS NULL CREATE TABLE dbo.history(
  id INT IDENTITY(1,1) PRIMARY KEY, ts DATETIME2(0) NOT NULL, [user] NVARCHAR(200), action NVARCHAR(100) NOT NULL,
  details NVARCHAR(500))
GO
IF OBJECT_ID(N'dbo.settings', N'U') IS NULL CREATE TABLE dbo.settings([key] VARCHAR(100) PRIMARY KEY, value NVARCHAR(MAX))
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'ix_visits_in') CREATE INDEX ix_visits_in ON dbo.visits(t_in)
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'ix_mships_client') CREATE INDEX ix_mships_client ON dbo.memberships(client_id)
GO
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = N'ix_files_owner') CREATE INDEX ix_files_owner ON dbo.files(owner_type, owner_id)
"""

# ---------------- SQLite (локальный запуск и автотесты) ----------------
SQLITE = """
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL, salt TEXT NOT NULL,
  pw_hash TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'admin', active INTEGER NOT NULL DEFAULT 1, created TEXT NOT NULL)
GO
CREATE TABLE IF NOT EXISTS clients(id INTEGER PRIMARY KEY, fio TEXT NOT NULL, phone TEXT NOT NULL,
  gender TEXT NOT NULL DEFAULT 'М', created TEXT NOT NULL)
GO
CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY, client_id INTEGER NOT NULL REFERENCES clients(id) ON DELETE CASCADE,
  [text] TEXT NOT NULL, author TEXT, created TEXT)
GO
CREATE TABLE IF NOT EXISTS plans(id INTEGER PRIMARY KEY, name TEXT NOT NULL, days INTEGER NOT NULL, visits INTEGER NOT NULL DEFAULT 0,
  price INTEGER NOT NULL, with_trainer INTEGER NOT NULL DEFAULT 0, freeze_days INTEGER NOT NULL DEFAULT 0, time_limit TEXT,
  free_reissues INTEGER NOT NULL DEFAULT 0, freeze_price INTEGER NOT NULL DEFAULT 500, reissue_price INTEGER NOT NULL DEFAULT 3000,
  activate_days INTEGER NOT NULL DEFAULT 30)
GO
CREATE TABLE IF NOT EXISTS trainers(id INTEGER PRIMARY KEY, fio TEXT NOT NULL, phone TEXT, specialty TEXT,
  work_days TEXT NOT NULL DEFAULT '1111100', work_from TEXT NOT NULL DEFAULT '09:00', work_to TEXT NOT NULL DEFAULT '18:00',
  active INTEGER NOT NULL DEFAULT 1, gender TEXT NOT NULL DEFAULT 'М', experience INTEGER NOT NULL DEFAULT 0,
  education TEXT, achievements TEXT)
GO
CREATE TABLE IF NOT EXISTS memberships(id INTEGER PRIMARY KEY, client_id INTEGER NOT NULL REFERENCES clients(id) ON DELETE CASCADE,
  plan_id INTEGER NOT NULL REFERENCES plans(id), trainer_id INTEGER REFERENCES trainers(id), start TEXT NOT NULL, [end] TEXT NOT NULL,
  price INTEGER NOT NULL, pay TEXT NOT NULL DEFAULT 'card', cash INTEGER NOT NULL DEFAULT 0, card INTEGER NOT NULL DEFAULT 0,
  created TEXT NOT NULL, created_by TEXT, hidden INTEGER NOT NULL DEFAULT 0, closed_reason TEXT,
  contract_signed INTEGER NOT NULL DEFAULT 0, contract_date TEXT, bonus_freeze INTEGER NOT NULL DEFAULT 0,
  bonus_reissues INTEGER NOT NULL DEFAULT 0, reissues_used INTEGER NOT NULL DEFAULT 0,
  activation TEXT NOT NULL DEFAULT 'fixed', activated TEXT, activate_by TEXT)
GO
CREATE TABLE IF NOT EXISTS freezes(id INTEGER PRIMARY KEY, membership_id INTEGER NOT NULL REFERENCES memberships(id) ON DELETE CASCADE,
  date_from TEXT NOT NULL, date_to TEXT NOT NULL, days INTEGER NOT NULL, free_days INTEGER NOT NULL DEFAULT 0,
  paid_days INTEGER NOT NULL DEFAULT 0, amount INTEGER NOT NULL DEFAULT 0, pay TEXT NOT NULL DEFAULT 'cash',
  cash INTEGER NOT NULL DEFAULT 0, card INTEGER NOT NULL DEFAULT 0, created TEXT NOT NULL, created_by TEXT)
GO
CREATE TABLE IF NOT EXISTS requests(id INTEGER PRIMARY KEY, kind TEXT NOT NULL, membership_id INTEGER NOT NULL, client_id INTEGER NOT NULL,
  requested_by TEXT, reason TEXT, payload TEXT, status TEXT NOT NULL DEFAULT 'new', created TEXT NOT NULL,
  resolved_by TEXT, resolved_at TEXT, comment TEXT)
GO
CREATE TABLE IF NOT EXISTS fines(id INTEGER PRIMARY KEY, ts TEXT NOT NULL, client_id INTEGER, reason TEXT NOT NULL, amount INTEGER NOT NULL,
  pay TEXT NOT NULL, cash INTEGER NOT NULL DEFAULT 0, card INTEGER NOT NULL DEFAULT 0, admin TEXT)
GO
CREATE TABLE IF NOT EXISTS expenses(id INTEGER PRIMARY KEY, ts TEXT NOT NULL, category TEXT NOT NULL, comment TEXT, amount INTEGER NOT NULL,
  pay TEXT NOT NULL, admin TEXT)
GO
CREATE TABLE IF NOT EXISTS shifts(id INTEGER PRIMARY KEY, [day] TEXT NOT NULL, closed_at TEXT NOT NULL, closed_by TEXT, cash_expected INTEGER NOT NULL,
  cash_counted INTEGER NOT NULL, diff INTEGER NOT NULL, comment TEXT)
GO
CREATE TABLE IF NOT EXISTS lockers(id INTEGER PRIMARY KEY, num INTEGER NOT NULL UNIQUE, zone TEXT NOT NULL, broken INTEGER NOT NULL DEFAULT 0)
GO
CREATE TABLE IF NOT EXISTS visits(id INTEGER PRIMARY KEY, client_id INTEGER NOT NULL REFERENCES clients(id) ON DELETE CASCADE,
  t_in TEXT NOT NULL, t_out TEXT, admin TEXT, locker_id INTEGER REFERENCES lockers(id) ON DELETE SET NULL)
GO
CREATE TABLE IF NOT EXISTS sessions(id INTEGER PRIMARY KEY, trainer_id INTEGER NOT NULL REFERENCES trainers(id) ON DELETE CASCADE,
  client_id INTEGER NOT NULL REFERENCES clients(id), [day] TEXT NOT NULL, t_from TEXT NOT NULL, t_to TEXT NOT NULL)
GO
CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, price INTEGER NOT NULL)
GO
CREATE TABLE IF NOT EXISTS sales(id INTEGER PRIMARY KEY, ts TEXT NOT NULL, product TEXT NOT NULL, qty INTEGER NOT NULL,
  amount INTEGER NOT NULL, pay TEXT NOT NULL, cash INTEGER NOT NULL DEFAULT 0, card INTEGER NOT NULL DEFAULT 0, admin TEXT)
GO
CREATE TABLE IF NOT EXISTS files(id INTEGER PRIMARY KEY, owner_type TEXT NOT NULL, owner_id INTEGER NOT NULL, name TEXT, mime TEXT,
  data BLOB NOT NULL, created TEXT NOT NULL)
GO
CREATE TABLE IF NOT EXISTS history(id INTEGER PRIMARY KEY, ts TEXT NOT NULL, [user] TEXT, action TEXT NOT NULL, details TEXT)
GO
CREATE TABLE IF NOT EXISTS settings([key] TEXT PRIMARY KEY, value TEXT)
GO
CREATE INDEX IF NOT EXISTS ix_visits_in ON visits(t_in)
GO
CREATE INDEX IF NOT EXISTS ix_mships_client ON memberships(client_id)
"""

if __name__ == "__main__":
    print("-- FitCore: схема для Microsoft SQL Server. Выполните в базе FitCore (кнопка Execute в SSMS).")
    print("-- CREATE DATABASE FitCore;  -- если базы ещё нет\nGO\nUSE FitCore\nGO")
    print(MSSQL.strip())
