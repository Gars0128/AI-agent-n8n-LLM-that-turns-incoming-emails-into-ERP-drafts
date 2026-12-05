return [{ json: { ...$('Need reply draft?').first().json, reply_draft: !!$input.first().json.id } }];
