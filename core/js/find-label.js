const l = $input.all().map(i => i.json).find(l => l.name === CFG.label);
return [{ json: { id: l ? l.id : null } }];
