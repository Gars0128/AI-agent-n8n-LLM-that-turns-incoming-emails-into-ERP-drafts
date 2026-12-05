return ($input.first().json.data || []).map(d => ({ json: d }));
