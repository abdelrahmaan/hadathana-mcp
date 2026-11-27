# Store literal segments; derive reports from reviewable relations

A hadith number is not a unit: one chain and matn can carry several numbers, one number can have
several routes, and some entries borrow a chain or refer back for the matn. We store text cut only
at what the page prints (segments), record every joining as a relation with a rule and a status, and
build reports from the two. Considered: one record per number, and one record per merged narration;
both write a guess into the data, and a wrong guess (copying a whole earlier chain adds a narrator
who is not in it) could not be undone.
