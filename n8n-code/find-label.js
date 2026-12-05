const l = $input.all().map(i => i.json).find(l => l.name === 'Do sprawdzenia');
return [{ json: { id: l ? l.id : null } }];
