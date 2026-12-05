const row = $input.first().json;
return [{ json: { route: row.status !== 'classified' ? 'REVIEW' : row.type, type: row.type, language: row.language } }];
