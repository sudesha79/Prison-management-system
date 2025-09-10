CREATE DATABASE IF NOT EXISTS prison_db;
USE prison_db;

-- Drop tables if they exist (for easy reset during development)
DROP TABLE IF EXISTS Visits;
DROP TABLE IF EXISTS Visitors;
DROP TABLE IF EXISTS Prisoners;
DROP TABLE IF EXISTS Users;

-- Users Table (Admin, Jailor, Visitor)
CREATE TABLE Users (
    user_id INT AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(50) UNIQUE NOT NULL,
    -- Changed from password_hash to password_plain
    password_plain VARCHAR(255) NOT NULL, -- Store PLAIN TEXT passwords
    role ENUM('Admin', 'Jailor', 'Visitor') NOT NULL,
    full_name VARCHAR(100) NOT NULL,
    is_active BOOLEAN DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- (Prisoners, Visitors, Visits tables remain the same as before)
CREATE TABLE Prisoners (
    prisoner_id INT AUTO_INCREMENT PRIMARY KEY,
    inmate_number VARCHAR(50) UNIQUE NOT NULL,
    first_name VARCHAR(50) NOT NULL,
    last_name VARCHAR(50) NOT NULL,
    date_of_birth DATE NULL,
    gender ENUM('Male', 'Female', 'Other') NULL,
    date_of_incarceration DATE NOT NULL,
    offense_details TEXT NOT NULL,
    sentence_details TEXT NULL,
    cell_location VARCHAR(100) NULL,
    status ENUM('Active', 'Released', 'Transferred', 'Deceased') DEFAULT 'Active' NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
);

CREATE TABLE Visitors (
    visitor_info_id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT UNIQUE NOT NULL,
    relationship_to_inmate VARCHAR(100) NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES Users(user_id) ON DELETE CASCADE
);

CREATE TABLE Visits (
    visit_id INT AUTO_INCREMENT PRIMARY KEY,
    visitor_user_id INT NOT NULL,
    prisoner_id INT NOT NULL,
    requested_datetime DATETIME NOT NULL,
    scheduled_datetime DATETIME NULL,
    status ENUM('Pending', 'Approved', 'Rejected', 'Completed', 'Cancelled', 'NoShow') DEFAULT 'Pending' NOT NULL,
    rejection_reason TEXT NULL,
    approved_by_user_id INT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    FOREIGN KEY (visitor_user_id) REFERENCES Users(user_id) ON DELETE CASCADE,
    FOREIGN KEY (prisoner_id) REFERENCES Prisoners(prisoner_id) ON DELETE CASCADE,
    FOREIGN KEY (approved_by_user_id) REFERENCES Users(user_id) ON DELETE SET NULL
);

-- Insert a default Admin user with a PLAIN TEXT password
INSERT INTO Users (username, password_plain, role, full_name)
VALUES ('admin', 'admin123', 'Admin', 'Default Admin'); -- <<< PLAIN TEXT PASSWORD HERE

-- You can add other users similarly if needed:
-- INSERT INTO Users (username, password_plain, role, full_name)
-- VALUES ('jailor1', 'jailorPass', 'Jailor', 'Test Jailor');
-- INSERT INTO Users (username, password_plain, role, full_name)
-- VALUES ('visitor1', 'visitorPass', 'Visitor', 'Test Visitor');
-- INSERT INTO Visitors (user_id, relationship_to_inmate)
-- VALUES ((SELECT user_id FROM Users WHERE username = 'visitor1'), 'Friend');