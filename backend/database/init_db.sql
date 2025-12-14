-- Create database
CREATE DATABASE timetable_db;

-- Create user
CREATE USER timetable_user WITH PASSWORD 'mypassword123';

-- Give permissions
GRANT ALL PRIVILEGES ON DATABASE timetable_db TO timetable_user;

-- Optional: connect to database
\c timetable_db

-- Grant schema permissions
GRANT ALL ON SCHEMA public TO timetable_user;
