CREATE TABLE categories (
	code VARCHAR(64) NOT NULL, 
	name VARCHAR(100) NOT NULL, 
	PRIMARY KEY (code)
);

CREATE TABLE decision_logs (
	id VARCHAR(36) NOT NULL, 
	request_id VARCHAR(36) NOT NULL, 
	explanation TEXT NOT NULL, 
	PRIMARY KEY (id)
);

CREATE INDEX ix_decision_logs_request_id ON decision_logs (request_id);

CREATE TABLE device_types (
	id VARCHAR(36) NOT NULL, 
	code VARCHAR(64) NOT NULL, 
	name VARCHAR(100) NOT NULL, 
	icon_key VARCHAR(100) NOT NULL, 
	version INTEGER NOT NULL, 
	archived BOOL NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (code)
);

CREATE TABLE floorplan_documents (
	id VARCHAR(36) NOT NULL, 
	version INTEGER NOT NULL, 
	document JSON NOT NULL, 
	updated_at DATETIME(6) NOT NULL, 
	PRIMARY KEY (id)
);

CREATE TABLE scenes (
	id VARCHAR(36) NOT NULL, 
	version INTEGER NOT NULL, 
	definition JSON NOT NULL, 
	PRIMARY KEY (id)
);

CREATE TABLE capabilities (
	device_type_id VARCHAR(36) NOT NULL, 
	`key` VARCHAR(64) NOT NULL, 
	definition JSON NOT NULL, 
	PRIMARY KEY (device_type_id, `key`), 
	FOREIGN KEY(device_type_id) REFERENCES device_types (id)
);

CREATE TABLE furniture_types (
	id VARCHAR(36) NOT NULL, 
	code VARCHAR(64) NOT NULL, 
	category VARCHAR(64) NOT NULL, 
	device_type_id VARCHAR(36), 
	definition JSON NOT NULL, 
	version INTEGER NOT NULL, 
	archived BOOL NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (code), 
	FOREIGN KEY(category) REFERENCES categories (code), 
	FOREIGN KEY(device_type_id) REFERENCES device_types (id)
);

CREATE TABLE rooms (
	id VARCHAR(36) NOT NULL, 
	floorplan_id VARCHAR(36) NOT NULL, 
	definition JSON NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(floorplan_id) REFERENCES floorplan_documents (id)
);

CREATE TABLE scene_executions (
	id VARCHAR(36) NOT NULL, 
	request_id VARCHAR(36) NOT NULL, 
	scene_id VARCHAR(36) NOT NULL, 
	snapshot JSON NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (request_id), 
	FOREIGN KEY(scene_id) REFERENCES scenes (id)
);

CREATE TABLE furniture (
	id VARCHAR(36) NOT NULL, 
	floorplan_id VARCHAR(36) NOT NULL, 
	type_id VARCHAR(36) NOT NULL, 
	room_id VARCHAR(36), 
	definition JSON NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(floorplan_id) REFERENCES floorplan_documents (id), 
	FOREIGN KEY(type_id) REFERENCES furniture_types (id), 
	FOREIGN KEY(room_id) REFERENCES rooms (id)
);

CREATE TABLE scheduled_actions (
	id VARCHAR(36) NOT NULL, 
	execution_id VARCHAR(36) NOT NULL, 
	action_id VARCHAR(64) NOT NULL, 
	due_at DATETIME(6) NOT NULL, 
	status VARCHAR(16) NOT NULL, 
	plan JSON NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (execution_id, action_id), 
	FOREIGN KEY(execution_id) REFERENCES scene_executions (id)
);

CREATE INDEX ix_scheduled_due ON scheduled_actions (status, due_at);

CREATE TABLE devices (
	id VARCHAR(36) NOT NULL, 
	furniture_id VARCHAR(36) NOT NULL, 
	device_type_id VARCHAR(36) NOT NULL, 
	name VARCHAR(100) NOT NULL, 
	room_id VARCHAR(36), 
	online BOOL NOT NULL, 
	state JSON NOT NULL, 
	state_version BIGINT NOT NULL, 
	physical_revision BIGINT NOT NULL, 
	last_seen_at DATETIME(6), 
	updated_at DATETIME(6) NOT NULL, 
	stale BOOL NOT NULL, 
	archived BOOL NOT NULL, 
	fault_kind VARCHAR(16) NOT NULL, 
	fault_until DATETIME(6), 
	PRIMARY KEY (id), 
	UNIQUE (furniture_id), 
	FOREIGN KEY(furniture_id) REFERENCES furniture (id), 
	FOREIGN KEY(device_type_id) REFERENCES device_types (id), 
	FOREIGN KEY(room_id) REFERENCES rooms (id)
);

CREATE TABLE command_logs (
	sequence BIGINT NOT NULL AUTO_INCREMENT, 
	request_id VARCHAR(36) NOT NULL, 
	device_id VARCHAR(36) NOT NULL, 
	user_id VARCHAR(36) NOT NULL, 
	payload_hash VARCHAR(64) NOT NULL, 
	capability VARCHAR(64) NOT NULL, 
	value JSON NOT NULL, 
	source VARCHAR(16) NOT NULL, 
	status VARCHAR(16) NOT NULL, 
	attempts INTEGER NOT NULL, 
	version BIGINT NOT NULL, 
	fence BIGINT NOT NULL, 
	created_at DATETIME(6) NOT NULL, 
	sent_at DATETIME(6), 
	finished_at DATETIME(6), 
	error_code VARCHAR(64), 
	PRIMARY KEY (sequence), 
	UNIQUE (request_id), 
	FOREIGN KEY(device_id) REFERENCES devices (id), 
	FOREIGN KEY(user_id) REFERENCES users (id)
);

CREATE INDEX ix_command_device_at ON command_logs (device_id, created_at, sequence);

CREATE TABLE device_fences (
	device_id VARCHAR(36) NOT NULL, 
	capability VARCHAR(64) NOT NULL, 
	value BIGINT NOT NULL, 
	PRIMARY KEY (device_id, capability), 
	FOREIGN KEY(device_id) REFERENCES devices (id)
);

CREATE TABLE device_leases (
	device_id VARCHAR(36) NOT NULL, 
	source VARCHAR(16) NOT NULL, 
	owner_id VARCHAR(36) NOT NULL, 
	expires_at DATETIME(6) NOT NULL, 
	PRIMARY KEY (device_id), 
	FOREIGN KEY(device_id) REFERENCES devices (id)
);

CREATE TABLE device_state_logs (
	id VARCHAR(36) NOT NULL, 
	device_id VARCHAR(36) NOT NULL, 
	at DATETIME(6) NOT NULL, 
	capability VARCHAR(64) NOT NULL, 
	value JSON NOT NULL, 
	state_version BIGINT NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(device_id) REFERENCES devices (id)
);

CREATE INDEX ix_state_device_at ON device_state_logs (device_id, at, id);

CREATE TABLE virtual_device_states (
	device_id VARCHAR(36) NOT NULL, 
	state JSON NOT NULL, 
	revision BIGINT NOT NULL, 
	PRIMARY KEY (device_id), 
	FOREIGN KEY(device_id) REFERENCES devices (id)
);

CREATE TABLE command_events (
	id VARCHAR(36) NOT NULL, 
	request_id VARCHAR(36) NOT NULL, 
	kind VARCHAR(32) NOT NULL, 
	at DATETIME(6) NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(request_id) REFERENCES command_logs (request_id)
);

CREATE INDEX ix_command_events_request_id ON command_events (request_id);

CREATE TABLE gateway_receipts (
	request_id VARCHAR(36) NOT NULL, 
	device_id VARCHAR(36) NOT NULL, 
	result JSON NOT NULL, 
	PRIMARY KEY (request_id), 
	FOREIGN KEY(request_id) REFERENCES command_logs (request_id), 
	FOREIGN KEY(device_id) REFERENCES devices (id)
);
