UPDATE automations
SET workspace_scope = CASE
    WHEN LOWER(REPLACE(CASE
    WHEN json_valid(cwds) THEN COALESCE(json_extract(cwds, '$[0]'), '')
    ELSE ''
END, char(92), '/')) = ''
        OR ('/' || LOWER(REPLACE(CASE
    WHEN json_valid(cwds) THEN COALESCE(json_extract(cwds, '$[0]'), '')
    ELSE ''
END, char(92), '/'))) GLOB '*/automation-[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]-[0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
        OR ('/' || LOWER(REPLACE(CASE
    WHEN json_valid(cwds) THEN COALESCE(json_extract(cwds, '$[0]'), '')
    ELSE ''
END, char(92), '/'))) GLOB '*/automation-[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]-task-[0-9]*'
        OR ('/' || LOWER(REPLACE(CASE
    WHEN json_valid(cwds) THEN COALESCE(json_extract(cwds, '$[0]'), '')
    ELSE ''
END, char(92), '/'))) GLOB '*/automation-[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]'
        OR ('/' || LOWER(REPLACE(CASE
    WHEN json_valid(cwds) THEN COALESCE(json_extract(cwds, '$[0]'), '')
    ELSE ''
END, char(92), '/'))) GLOB '*/automation-[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]([0-9]*)'
        OR ('/' || LOWER(REPLACE(CASE
    WHEN json_valid(cwds) THEN COALESCE(json_extract(cwds, '$[0]'), '')
    ELSE ''
END, char(92), '/'))) GLOB '*/automation-claw-[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]-[0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
        OR ('/' || LOWER(REPLACE(CASE
    WHEN json_valid(cwds) THEN COALESCE(json_extract(cwds, '$[0]'), '')
    ELSE ''
END, char(92), '/'))) GLOB '*/automation-claw-[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]-task-[0-9]*'
        OR ('/' || LOWER(REPLACE(CASE
    WHEN json_valid(cwds) THEN COALESCE(json_extract(cwds, '$[0]'), '')
    ELSE ''
END, char(92), '/'))) GLOB '*/automation-claw-[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]'
        OR ('/' || LOWER(REPLACE(CASE
    WHEN json_valid(cwds) THEN COALESCE(json_extract(cwds, '$[0]'), '')
    ELSE ''
END, char(92), '/'))) GLOB '*/automation-claw-[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]([0-9]*)'
        OR ('/' || LOWER(REPLACE(CASE
    WHEN json_valid(cwds) THEN COALESCE(json_extract(cwds, '$[0]'), '')
    ELSE ''
END, char(92), '/'))) GLOB '*/automation-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'
        OR ('/' || LOWER(REPLACE(CASE
    WHEN json_valid(cwds) THEN COALESCE(json_extract(cwds, '$[0]'), '')
    ELSE ''
END, char(92), '/'))) GLOB '*/automation-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]([0-9]*)'
        OR ('/' || LOWER(REPLACE(CASE
    WHEN json_valid(cwds) THEN COALESCE(json_extract(cwds, '$[0]'), '')
    ELSE ''
END, char(92), '/'))) GLOB '*/automation-claw-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]'
        OR ('/' || LOWER(REPLACE(CASE
    WHEN json_valid(cwds) THEN COALESCE(json_extract(cwds, '$[0]'), '')
    ELSE ''
END, char(92), '/'))) GLOB '*/automation-claw-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f]-[0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f][0-9a-f]([0-9]*)'
    THEN 'task'
    ELSE 'workspace'
END
WHERE workspace_scope IS NULL;