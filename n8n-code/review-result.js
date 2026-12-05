const cls = $('Log classification').first().json;
return result({ status: cls.status, note: `${cls.type || 'unclassified'} (confidence ${cls.confidence ?? '-'}): ${cls.reason}` });
