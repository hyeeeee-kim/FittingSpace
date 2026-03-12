CREATE TABLE raw_events (
    event_id NVARCHAR(64) PRIMARY KEY,
    event_name NVARCHAR(128) NOT NULL,
    event_domain NVARCHAR(32) NOT NULL,
    occurred_at_utc DATETIME2 NOT NULL,
    received_at_utc DATETIME2 NOT NULL,
    request_id NVARCHAR(128) NOT NULL,
    trace_id NVARCHAR(64) NOT NULL,
    session_id NVARCHAR(128) NULL,
    user_id NVARCHAR(128) NULL,
    anonymous_id NVARCHAR(128) NULL,
    platform NVARCHAR(32) NULL,
    locale NVARCHAR(32) NULL,
    language NVARCHAR(16) NULL,
    page NVARCHAR(64) NULL,
    selected_product_code NVARCHAR(128) NULL,
    payload_json NVARCHAR(MAX) NOT NULL,
    ingestion_source NVARCHAR(64) NOT NULL,
    created_at_utc DATETIME2 NOT NULL
);

CREATE TABLE blob_assets (
    asset_key NVARCHAR(512) PRIMARY KEY,
    asset_type NVARCHAR(64) NOT NULL,
    container_name NVARCHAR(128) NOT NULL,
    blob_name NVARCHAR(384) NOT NULL,
    content_type NVARCHAR(128) NULL,
    byte_size BIGINT NOT NULL,
    width INT NULL,
    height INT NULL,
    created_at_utc DATETIME2 NOT NULL,
    request_id NVARCHAR(128) NULL,
    trace_id NVARCHAR(64) NULL,
    session_id NVARCHAR(128) NULL,
    metadata_json NVARCHAR(MAX) NOT NULL
);

CREATE TABLE stream_metrics_1m (
    window_end_utc DATETIME2 NOT NULL,
    event_domain NVARCHAR(32) NOT NULL,
    request_count INT NOT NULL,
    error_count INT NOT NULL,
    error_rate FLOAT NOT NULL,
    avg_latency_ms FLOAT NULL,
    avg_style_score FLOAT NULL,
    style_upload_count INT NOT NULL,
    tryon_completed_count INT NOT NULL,
    recommendation_click_count INT NOT NULL,
    CONSTRAINT PK_stream_metrics_1m PRIMARY KEY (window_end_utc, event_domain)
);

CREATE TABLE assistant_metrics_windowed (
    window_end_utc DATETIME2 NOT NULL,
    window_minutes INT NOT NULL,
    assistant_request_count INT NOT NULL,
    chat_request_count INT NOT NULL,
    style_request_count INT NOT NULL,
    orchestrate_request_count INT NOT NULL,
    routed_chat_count INT NOT NULL,
    routed_style_count INT NOT NULL,
    routed_recommend_count INT NOT NULL,
    routed_hybrid_count INT NOT NULL,
    error_count INT NOT NULL,
    error_rate FLOAT NOT NULL,
    avg_latency_ms FLOAT NULL,
    avg_tokens_in FLOAT NULL,
    avg_tokens_out FLOAT NULL,
    avg_style_score FLOAT NULL,
    avg_recommendation_hit_count FLOAT NULL,
    style_upload_count INT NOT NULL,
    style_scored_count INT NOT NULL,
    recommendation_click_count INT NOT NULL,
    recommendation_success_count INT NOT NULL,
    upload_to_style_rate FLOAT NOT NULL,
    style_to_recommend_rate FLOAT NOT NULL,
    upload_to_recommend_rate FLOAT NOT NULL,
    hybrid_request_count INT NOT NULL,
    hybrid_success_count INT NOT NULL,
    hybrid_success_rate FLOAT NOT NULL,
    CONSTRAINT PK_assistant_metrics_windowed PRIMARY KEY (window_end_utc, window_minutes)
);

CREATE TABLE realtime_metrics_windowed (
    window_end_utc DATETIME2 NOT NULL,
    window_minutes INT NOT NULL,
    session_started_count INT NOT NULL,
    session_stopped_count INT NOT NULL,
    frame_sample_count INT NOT NULL,
    quality_issue_frame_count INT NOT NULL,
    high_latency_frame_count INT NOT NULL,
    avg_latency_ms FLOAT NULL,
    avg_face_area_ratio FLOAT NULL,
    avg_blur_var FLOAT NULL,
    avg_yaw FLOAT NULL,
    avg_roll FLOAT NULL,
    avg_r1_shoulder_hip FLOAT NULL,
    avg_r2_waist_hip FLOAT NULL,
    avg_r3_waist_shoulder FLOAT NULL,
    avg_r4_abdomen FLOAT NULL,
    avg_bmi FLOAT NULL,
    CONSTRAINT PK_realtime_metrics_windowed PRIMARY KEY (window_end_utc, window_minutes)
);

CREATE TABLE realtime_anomaly_windowed (
    window_end_utc DATETIME2 NOT NULL,
    frame_sample_count INT NOT NULL,
    avg_latency_ms FLOAT NULL,
    avg_blur_var FLOAT NULL,
    avg_face_area_ratio FLOAT NULL,
    latency_anomaly_score FLOAT NULL,
    latency_is_anomaly INT NOT NULL,
    blur_anomaly_score FLOAT NULL,
    blur_is_anomaly INT NOT NULL,
    CONSTRAINT PK_realtime_anomaly_windowed PRIMARY KEY (window_end_utc)
);

CREATE TABLE ops_alert_log (
    alert_id NVARCHAR(64) PRIMARY KEY,
    alert_type NVARCHAR(64) NOT NULL,
    window_end_utc DATETIME2 NOT NULL,
    severity NVARCHAR(16) NOT NULL,
    message NVARCHAR(1000) NOT NULL,
    sent_at_utc DATETIME2 NULL,
    status NVARCHAR(32) NOT NULL,
    CONSTRAINT UQ_ops_alert_log UNIQUE (alert_type, window_end_utc)
);

CREATE TABLE daily_ops_summary (
    summary_date DATE PRIMARY KEY,
    summary_json NVARCHAR(MAX) NOT NULL,
    created_at_utc DATETIME2 NOT NULL
);
