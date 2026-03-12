WITH normalized AS (
    SELECT
        System.Timestamp() AS event_time,
        event_name,
        CASE
            WHEN CHARINDEX('.', event_name) > 0
                 AND CHARINDEX('.', event_name, CHARINDEX('.', event_name) + 1) > 0
            THEN SUBSTRING(event_name, 1, CHARINDEX('.', event_name, CHARINDEX('.', event_name) + 1) - 1)
            ELSE event_name
        END AS event_domain,
        request_id,
        trace_id,
        session_id,
        TRY_CAST(GetRecordPropertyValue(payload, 'latency_ms') AS float) AS latency_ms,
        TRY_CAST(GetRecordPropertyValue(payload, 'tokens_in') AS float) AS tokens_in,
        TRY_CAST(GetRecordPropertyValue(payload, 'tokens_out') AS float) AS tokens_out,
        TRY_CAST(GetRecordPropertyValue(payload, 'style_score') AS float) AS style_score,
        TRY_CAST(GetRecordPropertyValue(payload, 'recommendation_hit_count') AS float) AS recommendation_hit_count,
        TRY_CAST(GetRecordPropertyValue(payload, 'face_area_ratio') AS float) AS face_area_ratio,
        TRY_CAST(GetRecordPropertyValue(payload, 'blur_var') AS float) AS blur_var,
        TRY_CAST(GetRecordPropertyValue(payload, 'yaw') AS float) AS yaw,
        TRY_CAST(GetRecordPropertyValue(payload, 'roll') AS float) AS roll,
        TRY_CAST(GetRecordPropertyValue(payload, 'r1_shoulder_hip') AS float) AS r1_shoulder_hip,
        TRY_CAST(GetRecordPropertyValue(payload, 'r2_waist_hip') AS float) AS r2_waist_hip,
        TRY_CAST(GetRecordPropertyValue(payload, 'r3_waist_shoulder') AS float) AS r3_waist_shoulder,
        TRY_CAST(GetRecordPropertyValue(payload, 'r4_abdomen') AS float) AS r4_abdomen,
        TRY_CAST(GetRecordPropertyValue(payload, 'bmi') AS float) AS bmi,
        TRY_CAST(GetRecordPropertyValue(payload, 'quality_flag_count') AS bigint) AS quality_flag_count,
        TRY_CAST(GetRecordPropertyValue(payload, 'has_quality_issue') AS bigint) AS has_quality_issue,
        LOWER(CAST(GetRecordPropertyValue(payload, 'routed_intent') AS nvarchar(max))) AS routed_intent,
        LOWER(CAST(GetRecordPropertyValue(payload, 'intent') AS nvarchar(max))) AS flow_intent,
        CASE WHEN event_name LIKE '%.failed' THEN 1 ELSE 0 END AS error_flag,
        CASE WHEN event_name = 'fs.fit.style_upload_completed' THEN 1 ELSE 0 END AS style_upload_flag,
        CASE WHEN event_name = 'fs.fit.style_scored' THEN 1 ELSE 0 END AS style_scored_flag,
        CASE WHEN event_name = 'fs.fit.tryon_completed' THEN 1 ELSE 0 END AS tryon_completed_flag,
        CASE WHEN event_name = 'fs.shop.recommendation_clicked' THEN 1 ELSE 0 END AS recommendation_click_flag,
        CASE WHEN event_name = 'fs.chat.hybrid_started' THEN 1 ELSE 0 END AS hybrid_request_flag,
        CASE WHEN event_name = 'fs.chat.hybrid_succeeded' THEN 1 ELSE 0 END AS hybrid_success_flag,
        CASE WHEN event_name = 'fs.dx.realtime_session_started' THEN 1 ELSE 0 END AS realtime_session_started_flag,
        CASE WHEN event_name = 'fs.dx.realtime_frame_processed' THEN 1 ELSE 0 END AS realtime_frame_flag,
        CASE WHEN event_name = 'fs.dx.realtime_session_stopped' THEN 1 ELSE 0 END AS realtime_session_stopped_flag,
        CASE
            WHEN event_name = 'fs.chat.user_message_sent'
             AND LOWER(CAST(GetRecordPropertyValue(payload, 'intent') AS nvarchar(max))) = 'poc'
            THEN 1 ELSE 0
        END AS chat_request_flag,
        CASE
            WHEN event_name = 'fs.chat.user_message_sent'
             AND LOWER(CAST(GetRecordPropertyValue(payload, 'intent') AS nvarchar(max))) = 'style_eval'
            THEN 1 ELSE 0
        END AS style_request_flag,
        CASE WHEN event_name = 'fs.chat.intent_routed' THEN 1 ELSE 0 END AS orchestrate_request_flag
    FROM inputEventHub
),
assistant_source AS (
    SELECT *
    FROM normalized
    WHERE event_name LIKE 'fs.chat.%'
       OR event_name LIKE 'fs.ai.%'
       OR event_name = 'fs.fit.style_upload_completed'
       OR event_name = 'fs.fit.style_scored'
       OR event_name = 'fs.shop.recommendation_clicked'
),
assistant_1m_base AS (
    SELECT
        System.Timestamp() AS window_end_utc,
        1 AS window_minutes,
        SUM(chat_request_flag) + SUM(style_request_flag) + SUM(orchestrate_request_flag) AS assistant_request_count,
        SUM(chat_request_flag) AS chat_request_count,
        SUM(style_request_flag) AS style_request_count,
        SUM(orchestrate_request_flag) AS orchestrate_request_count,
        SUM(CASE WHEN event_name = 'fs.chat.intent_routed' AND routed_intent = 'chat' THEN 1 ELSE 0 END) AS routed_chat_count,
        SUM(CASE WHEN event_name = 'fs.chat.intent_routed' AND routed_intent = 'style' THEN 1 ELSE 0 END) AS routed_style_count,
        SUM(CASE WHEN event_name = 'fs.chat.intent_routed' AND routed_intent = 'recommend' THEN 1 ELSE 0 END) AS routed_recommend_count,
        SUM(CASE WHEN event_name = 'fs.chat.intent_routed' AND routed_intent = 'hybrid' THEN 1 ELSE 0 END) AS routed_hybrid_count,
        SUM(error_flag) AS error_count,
        CASE
            WHEN (SUM(chat_request_flag) + SUM(style_request_flag) + SUM(orchestrate_request_flag)) = 0 THEN 0
            ELSE (100.0 * SUM(error_flag)) / (SUM(chat_request_flag) + SUM(style_request_flag) + SUM(orchestrate_request_flag))
        END AS error_rate,
        AVG(
            CASE
                WHEN event_name IN ('fs.ai.generation_succeeded', 'fs.chat.hybrid_succeeded', 'fs.chat.hybrid_failed')
                THEN latency_ms
                ELSE NULL
            END
        ) AS avg_latency_ms,
        AVG(CASE WHEN event_name = 'fs.ai.generation_succeeded' THEN tokens_in ELSE NULL END) AS avg_tokens_in,
        AVG(CASE WHEN event_name = 'fs.ai.generation_succeeded' THEN tokens_out ELSE NULL END) AS avg_tokens_out,
        AVG(CASE WHEN style_score IS NOT NULL THEN style_score ELSE NULL END) AS avg_style_score,
        AVG(CASE WHEN recommendation_hit_count IS NOT NULL THEN recommendation_hit_count ELSE NULL END) AS avg_recommendation_hit_count,
        SUM(style_upload_flag) AS style_upload_count,
        SUM(style_scored_flag) AS style_scored_count,
        SUM(recommendation_click_flag) AS recommendation_click_count,
        SUM(CASE WHEN event_name = 'fs.chat.hybrid_succeeded' AND recommendation_hit_count > 0 THEN 1 ELSE 0 END) AS recommendation_success_count,
        CASE
            WHEN SUM(style_upload_flag) = 0 THEN 0
            ELSE (100.0 * SUM(style_scored_flag)) / SUM(style_upload_flag)
        END AS upload_to_style_rate,
        CASE
            WHEN SUM(style_scored_flag) = 0 THEN 0
            ELSE (
                100.0 * SUM(CASE WHEN event_name = 'fs.chat.hybrid_succeeded' AND recommendation_hit_count > 0 THEN 1 ELSE 0 END)
            ) / SUM(style_scored_flag)
        END AS style_to_recommend_rate,
        CASE
            WHEN SUM(style_upload_flag) = 0 THEN 0
            ELSE (
                100.0 * SUM(CASE WHEN event_name = 'fs.chat.hybrid_succeeded' AND recommendation_hit_count > 0 THEN 1 ELSE 0 END)
            ) / SUM(style_upload_flag)
        END AS upload_to_recommend_rate,
        SUM(hybrid_request_flag) AS hybrid_request_count,
        SUM(hybrid_success_flag) AS hybrid_success_count,
        CASE
            WHEN SUM(hybrid_request_flag) = 0 THEN 0
            ELSE (100.0 * SUM(hybrid_success_flag)) / SUM(hybrid_request_flag)
        END AS hybrid_success_rate
    FROM assistant_source TIMESTAMP BY event_time
    GROUP BY TumblingWindow(minute, 1)
),
assistant_5m_base AS (
    SELECT
        System.Timestamp() AS window_end_utc,
        5 AS window_minutes,
        SUM(chat_request_flag) + SUM(style_request_flag) + SUM(orchestrate_request_flag) AS assistant_request_count,
        SUM(chat_request_flag) AS chat_request_count,
        SUM(style_request_flag) AS style_request_count,
        SUM(orchestrate_request_flag) AS orchestrate_request_count,
        SUM(CASE WHEN event_name = 'fs.chat.intent_routed' AND routed_intent = 'chat' THEN 1 ELSE 0 END) AS routed_chat_count,
        SUM(CASE WHEN event_name = 'fs.chat.intent_routed' AND routed_intent = 'style' THEN 1 ELSE 0 END) AS routed_style_count,
        SUM(CASE WHEN event_name = 'fs.chat.intent_routed' AND routed_intent = 'recommend' THEN 1 ELSE 0 END) AS routed_recommend_count,
        SUM(CASE WHEN event_name = 'fs.chat.intent_routed' AND routed_intent = 'hybrid' THEN 1 ELSE 0 END) AS routed_hybrid_count,
        SUM(error_flag) AS error_count,
        CASE
            WHEN (SUM(chat_request_flag) + SUM(style_request_flag) + SUM(orchestrate_request_flag)) = 0 THEN 0
            ELSE (100.0 * SUM(error_flag)) / (SUM(chat_request_flag) + SUM(style_request_flag) + SUM(orchestrate_request_flag))
        END AS error_rate,
        AVG(
            CASE
                WHEN event_name IN ('fs.ai.generation_succeeded', 'fs.chat.hybrid_succeeded', 'fs.chat.hybrid_failed')
                THEN latency_ms
                ELSE NULL
            END
        ) AS avg_latency_ms,
        AVG(CASE WHEN event_name = 'fs.ai.generation_succeeded' THEN tokens_in ELSE NULL END) AS avg_tokens_in,
        AVG(CASE WHEN event_name = 'fs.ai.generation_succeeded' THEN tokens_out ELSE NULL END) AS avg_tokens_out,
        AVG(CASE WHEN style_score IS NOT NULL THEN style_score ELSE NULL END) AS avg_style_score,
        AVG(CASE WHEN recommendation_hit_count IS NOT NULL THEN recommendation_hit_count ELSE NULL END) AS avg_recommendation_hit_count,
        SUM(style_upload_flag) AS style_upload_count,
        SUM(style_scored_flag) AS style_scored_count,
        SUM(recommendation_click_flag) AS recommendation_click_count,
        SUM(CASE WHEN event_name = 'fs.chat.hybrid_succeeded' AND recommendation_hit_count > 0 THEN 1 ELSE 0 END) AS recommendation_success_count,
        CASE
            WHEN SUM(style_upload_flag) = 0 THEN 0
            ELSE (100.0 * SUM(style_scored_flag)) / SUM(style_upload_flag)
        END AS upload_to_style_rate,
        CASE
            WHEN SUM(style_scored_flag) = 0 THEN 0
            ELSE (
                100.0 * SUM(CASE WHEN event_name = 'fs.chat.hybrid_succeeded' AND recommendation_hit_count > 0 THEN 1 ELSE 0 END)
            ) / SUM(style_scored_flag)
        END AS style_to_recommend_rate,
        CASE
            WHEN SUM(style_upload_flag) = 0 THEN 0
            ELSE (
                100.0 * SUM(CASE WHEN event_name = 'fs.chat.hybrid_succeeded' AND recommendation_hit_count > 0 THEN 1 ELSE 0 END)
            ) / SUM(style_upload_flag)
        END AS upload_to_recommend_rate,
        SUM(hybrid_request_flag) AS hybrid_request_count,
        SUM(hybrid_success_flag) AS hybrid_success_count,
        CASE
            WHEN SUM(hybrid_request_flag) = 0 THEN 0
            ELSE (100.0 * SUM(hybrid_success_flag)) / SUM(hybrid_request_flag)
        END AS hybrid_success_rate
    FROM assistant_source TIMESTAMP BY event_time
    GROUP BY HoppingWindow(minute, 5, 1)
),
assistant_windowed AS (
    SELECT * FROM assistant_1m_base
    UNION ALL
    SELECT * FROM assistant_5m_base
),
realtime_source AS (
    SELECT *
    FROM normalized
    WHERE event_name LIKE 'fs.dx.realtime_%'
),
realtime_1m_base AS (
    SELECT
        System.Timestamp() AS window_end_utc,
        1 AS window_minutes,
        SUM(realtime_session_started_flag) AS session_started_count,
        SUM(realtime_session_stopped_flag) AS session_stopped_count,
        SUM(realtime_frame_flag) AS frame_sample_count,
        SUM(CASE WHEN event_name = 'fs.dx.realtime_frame_processed' AND has_quality_issue = 1 THEN 1 ELSE 0 END) AS quality_issue_frame_count,
        SUM(CASE WHEN event_name = 'fs.dx.realtime_frame_processed' AND latency_ms > 1200 THEN 1 ELSE 0 END) AS high_latency_frame_count,
        AVG(CASE WHEN event_name = 'fs.dx.realtime_frame_processed' THEN latency_ms ELSE NULL END) AS avg_latency_ms,
        AVG(CASE WHEN event_name = 'fs.dx.realtime_frame_processed' THEN face_area_ratio ELSE NULL END) AS avg_face_area_ratio,
        AVG(CASE WHEN event_name = 'fs.dx.realtime_frame_processed' THEN blur_var ELSE NULL END) AS avg_blur_var,
        AVG(CASE WHEN event_name = 'fs.dx.realtime_frame_processed' THEN yaw ELSE NULL END) AS avg_yaw,
        AVG(CASE WHEN event_name = 'fs.dx.realtime_frame_processed' THEN roll ELSE NULL END) AS avg_roll,
        AVG(CASE WHEN event_name = 'fs.dx.realtime_frame_processed' THEN r1_shoulder_hip ELSE NULL END) AS avg_r1_shoulder_hip,
        AVG(CASE WHEN event_name = 'fs.dx.realtime_frame_processed' THEN r2_waist_hip ELSE NULL END) AS avg_r2_waist_hip,
        AVG(CASE WHEN event_name = 'fs.dx.realtime_frame_processed' THEN r3_waist_shoulder ELSE NULL END) AS avg_r3_waist_shoulder,
        AVG(CASE WHEN event_name = 'fs.dx.realtime_frame_processed' THEN r4_abdomen ELSE NULL END) AS avg_r4_abdomen,
        AVG(CASE WHEN event_name = 'fs.dx.realtime_frame_processed' THEN bmi ELSE NULL END) AS avg_bmi
    FROM realtime_source TIMESTAMP BY event_time
    GROUP BY TumblingWindow(minute, 1)
),
realtime_5m_base AS (
    SELECT
        System.Timestamp() AS window_end_utc,
        5 AS window_minutes,
        SUM(realtime_session_started_flag) AS session_started_count,
        SUM(realtime_session_stopped_flag) AS session_stopped_count,
        SUM(realtime_frame_flag) AS frame_sample_count,
        SUM(CASE WHEN event_name = 'fs.dx.realtime_frame_processed' AND has_quality_issue = 1 THEN 1 ELSE 0 END) AS quality_issue_frame_count,
        SUM(CASE WHEN event_name = 'fs.dx.realtime_frame_processed' AND latency_ms > 1200 THEN 1 ELSE 0 END) AS high_latency_frame_count,
        AVG(CASE WHEN event_name = 'fs.dx.realtime_frame_processed' THEN latency_ms ELSE NULL END) AS avg_latency_ms,
        AVG(CASE WHEN event_name = 'fs.dx.realtime_frame_processed' THEN face_area_ratio ELSE NULL END) AS avg_face_area_ratio,
        AVG(CASE WHEN event_name = 'fs.dx.realtime_frame_processed' THEN blur_var ELSE NULL END) AS avg_blur_var,
        AVG(CASE WHEN event_name = 'fs.dx.realtime_frame_processed' THEN yaw ELSE NULL END) AS avg_yaw,
        AVG(CASE WHEN event_name = 'fs.dx.realtime_frame_processed' THEN roll ELSE NULL END) AS avg_roll,
        AVG(CASE WHEN event_name = 'fs.dx.realtime_frame_processed' THEN r1_shoulder_hip ELSE NULL END) AS avg_r1_shoulder_hip,
        AVG(CASE WHEN event_name = 'fs.dx.realtime_frame_processed' THEN r2_waist_hip ELSE NULL END) AS avg_r2_waist_hip,
        AVG(CASE WHEN event_name = 'fs.dx.realtime_frame_processed' THEN r3_waist_shoulder ELSE NULL END) AS avg_r3_waist_shoulder,
        AVG(CASE WHEN event_name = 'fs.dx.realtime_frame_processed' THEN r4_abdomen ELSE NULL END) AS avg_r4_abdomen,
        AVG(CASE WHEN event_name = 'fs.dx.realtime_frame_processed' THEN bmi ELSE NULL END) AS avg_bmi
    FROM realtime_source TIMESTAMP BY event_time
    GROUP BY HoppingWindow(minute, 5, 1)
),
realtime_windowed AS (
    SELECT * FROM realtime_1m_base
    UNION ALL
    SELECT * FROM realtime_5m_base
),
realtime_anomaly_base AS (
    SELECT
        window_end_utc,
        frame_sample_count,
        avg_latency_ms,
        avg_blur_var,
        avg_face_area_ratio,
        TRY_CAST(
            GetRecordPropertyValue(
                AnomalyDetection_SpikeAndDip(avg_latency_ms, 95, 20, 'spikesanddips') OVER (LIMIT DURATION(minute, 20)),
                'Score'
            ) AS float
        ) AS latency_anomaly_score,
        CASE
            WHEN TRY_CAST(
                GetRecordPropertyValue(
                    AnomalyDetection_SpikeAndDip(avg_latency_ms, 95, 20, 'spikesanddips') OVER (LIMIT DURATION(minute, 20)),
                    'IsAnomaly'
                ) AS bigint
            ) = 1
            THEN 1 ELSE 0
        END AS latency_is_anomaly,
        TRY_CAST(
            GetRecordPropertyValue(
                AnomalyDetection_SpikeAndDip(avg_blur_var, 95, 20, 'spikesanddips') OVER (LIMIT DURATION(minute, 20)),
                'Score'
            ) AS float
        ) AS blur_anomaly_score,
        CASE
            WHEN TRY_CAST(
                GetRecordPropertyValue(
                    AnomalyDetection_SpikeAndDip(avg_blur_var, 95, 20, 'spikesanddips') OVER (LIMIT DURATION(minute, 20)),
                    'IsAnomaly'
                ) AS bigint
            ) = 1
            THEN 1 ELSE 0
        END AS blur_is_anomaly
    FROM realtime_1m_base TIMESTAMP BY window_end_utc
)
SELECT
    System.Timestamp() AS window_end_utc,
    event_domain,
    COUNT(*) AS request_count,
    SUM(error_flag) AS error_count,
    CASE WHEN COUNT(*) = 0 THEN 0 ELSE (100.0 * SUM(error_flag)) / COUNT(*) END AS error_rate,
    AVG(latency_ms) AS avg_latency_ms,
    AVG(style_score) AS avg_style_score,
    SUM(style_upload_flag) AS style_upload_count,
    SUM(tryon_completed_flag) AS tryon_completed_count,
    SUM(recommendation_click_flag) AS recommendation_click_count
INTO outputSql
FROM normalized TIMESTAMP BY event_time
GROUP BY event_domain, TumblingWindow(minute, 1);

SELECT
    System.Timestamp() AS window_end_utc,
    event_domain,
    COUNT(*) AS request_count,
    SUM(error_flag) AS error_count,
    CASE WHEN COUNT(*) = 0 THEN 0 ELSE (100.0 * SUM(error_flag)) / COUNT(*) END AS error_rate,
    AVG(latency_ms) AS avg_latency_ms,
    AVG(style_score) AS avg_style_score,
    SUM(style_upload_flag) AS style_upload_count,
    SUM(tryon_completed_flag) AS tryon_completed_count,
    SUM(recommendation_click_flag) AS recommendation_click_count
INTO outputPowerBI
FROM normalized TIMESTAMP BY event_time
GROUP BY event_domain, HoppingWindow(minute, 5, 1);

SELECT *
INTO outputAssistantSql
FROM assistant_windowed;

SELECT *
INTO outputAssistantPowerBI
FROM assistant_windowed;

SELECT *
INTO outputRealtimeSql
FROM realtime_windowed;

SELECT *
INTO outputRealtimePowerBI
FROM realtime_windowed;

SELECT *
INTO outputRealtimeAnomalySql
FROM realtime_anomaly_base;

SELECT *
INTO outputRealtimeAnomalyPowerBI
FROM realtime_anomaly_base;
