CREATE TABLE IF NOT EXISTS measurements (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  sensor_id VARCHAR(64) NOT NULL,
  sensor_type VARCHAR(16) NOT NULL,
  measured_at DATETIME(6) NOT NULL,
  `value` DOUBLE NOT NULL,
  unit VARCHAR(16) NOT NULL,
  raw_value DOUBLE NOT NULL,
  raw_unit VARCHAR(16) NOT NULL,
  lat DECIMAL(8,6) NOT NULL,
  lon DECIMAL(9,6) NOT NULL,
  delta DOUBLE NULL,
  is_anomaly TINYINT(1) NOT NULL DEFAULT 0,
  anomaly_reason VARCHAR(64) NULL,
  message_id CHAR(32) NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  PRIMARY KEY (id),
  UNIQUE KEY uq_sensor_time (sensor_id, measured_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
