def complaint_group(value, config):
    """Map source labels without altering their stored original spelling.

    NYC started mixing the two heat labels in November 2026. Keep the
    correction versioned so older snapshots and model configs remain reproducible.
    """
    if (config.source == 'nyc311:erm2-nwe9'
            and config.category_mapping_version == 'nyc311-groups-v3-heat-aliases'
            and value == 'Heat/Hot Water'):
        value = 'HEAT/HOT WATER'
    return value if value in config.categories else 'OTHER'
