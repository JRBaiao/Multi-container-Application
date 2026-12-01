-- =============================================================================
-- TaskFlow — database initialisation script
--
-- The official MySQL image runs every *.sql file in /docker-entrypoint-initdb.d
-- ONLY the first time the container starts with an empty data volume.
-- It runs against the database named in MYSQL_DATABASE (from .env), so the
-- database name is intentionally not hardcoded here.
--
-- To re-run this script: docker compose down -v && docker compose up --build -d
-- (WARNING: -v deletes all stored data.)
-- =============================================================================

SET NAMES utf8mb4;
SET time_zone = '+00:00';

-- -----------------------------------------------------------------------------
-- tasks: the main table
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS tasks (
    id          INT UNSIGNED NOT NULL AUTO_INCREMENT,
    title       VARCHAR(150) NOT NULL,
    description TEXT NULL,
    status      ENUM('pending', 'in_progress', 'completed') NOT NULL DEFAULT 'pending',
    priority    ENUM('low', 'medium', 'high')               NOT NULL DEFAULT 'medium',
    due_date    DATE NULL,
    created_at  TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at  TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    INDEX idx_tasks_status   (status),
    INDEX idx_tasks_priority (priority),
    INDEX idx_tasks_due_date (due_date)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

-- -----------------------------------------------------------------------------
-- activity_log: powers the "Recent activity" panel.
-- task_id has no foreign key on purpose, so history survives task deletion.
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS activity_log (
    id          INT UNSIGNED NOT NULL AUTO_INCREMENT,
    task_id     INT UNSIGNED NULL,
    task_title  VARCHAR(150) NOT NULL,
    action      ENUM('created', 'updated', 'status_changed', 'deleted') NOT NULL,
    details     VARCHAR(255) NULL,
    created_at  TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    INDEX idx_activity_created_at (created_at)
) ENGINE = InnoDB DEFAULT CHARSET = utf8mb4 COLLATE = utf8mb4_unicode_ci;

-- -----------------------------------------------------------------------------
-- Sample data. Due dates are relative to the day the database is created,
-- so the dashboard always shows a realistic mix of upcoming and overdue work.
-- -----------------------------------------------------------------------------
INSERT INTO tasks (title, description, status, priority, due_date, created_at) VALUES
('Set up Docker Compose environment',
 'Create the Flask and MySQL services, the internal network and the persistent volume.',
 'completed', 'high', CURDATE() - INTERVAL 6 DAY, NOW() - INTERVAL 10 DAY),
('Design the database schema',
 'Define the tasks table, indexes and the initialisation script.',
 'completed', 'high', CURDATE() - INTERVAL 5 DAY, NOW() - INTERVAL 9 DAY),
('Implement REST API endpoints',
 'CRUD endpoints for tasks plus statistics and health check routes.',
 'completed', 'high', CURDATE() - INTERVAL 3 DAY, NOW() - INTERVAL 8 DAY),
('Write pytest API tests',
 'Cover validation errors, status codes and the happy path for every endpoint.',
 'in_progress', 'medium', CURDATE() + INTERVAL 2 DAY, NOW() - INTERVAL 6 DAY),
('Build the dashboard UI',
 'KPI cards, Chart.js charts, task table, activity feed and dark mode.',
 'in_progress', 'high', CURDATE() + INTERVAL 4 DAY, NOW() - INTERVAL 5 DAY),
('Review container security settings',
 'Confirm the Flask container runs as a non-root user and MySQL is not published.',
 'pending', 'high', CURDATE() - INTERVAL 1 DAY, NOW() - INTERVAL 4 DAY),
('Update README documentation',
 'Add architecture diagram, curl examples and troubleshooting commands.',
 'pending', 'medium', CURDATE() + INTERVAL 7 DAY, NOW() - INTERVAL 3 DAY),
('Test database persistence',
 'Restart the containers and confirm that tasks survive.',
 'pending', 'medium', CURDATE() - INTERVAL 2 DAY, NOW() - INTERVAL 3 DAY),
('Add database backup script',
 'Use mysqldump through docker compose exec to export the data.',
 'pending', 'low', CURDATE() + INTERVAL 14 DAY, NOW() - INTERVAL 2 DAY),
('Record a project demo video',
 NULL,
 'pending', 'low', NULL, NOW() - INTERVAL 1 DAY);

-- Seed the activity feed so the panel is not empty on first launch.
INSERT INTO activity_log (task_id, task_title, action, details, created_at)
SELECT id, title, 'created', CONCAT(UPPER(LEFT(priority, 1)), SUBSTRING(priority, 2), ' priority'), created_at
FROM tasks;

INSERT INTO activity_log (task_id, task_title, action, details, created_at)
SELECT id, title, 'status_changed',
       CASE status WHEN 'completed' THEN 'Pending → Completed' ELSE 'Pending → In progress' END,
       created_at + INTERVAL 1 DAY
FROM tasks
WHERE status <> 'pending';
