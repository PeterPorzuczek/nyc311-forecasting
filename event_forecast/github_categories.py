def category_names(policy):
    if policy is None:
        return ['issue']
    if not isinstance(policy, dict) or set(policy) != {'categories', 'fallback'}:
        raise ValueError('Category policy requires categories and fallback')
    names = [policy['fallback']]
    if not isinstance(policy['categories'], list) or not policy['categories']:
        raise ValueError('Declare at least one label category')
    for rule in policy['categories']:
        if not isinstance(rule, dict) or set(rule) != {'name', 'labels'}:
            raise ValueError('Each category requires name and labels')
        names.append(rule['name'])
        if (not isinstance(rule['labels'], list) or not rule['labels']
                or any(not isinstance(value, str) or not value.strip() for value in rule['labels'])):
            raise ValueError('Category labels must be nonempty strings')
    if any(not isinstance(name, str) or not name.strip() for name in names) or len(set(names)) != len(names):
        raise ValueError('Category names and fallback must be distinct nonempty strings')
    return [*names[1:], names[0]]


def classify_issue(item, policy):
    if policy is None:
        return 'issue', []
    labels = item.get('labels')
    if not isinstance(labels, list) or any(not isinstance(label, dict) or not isinstance(label.get('name'), str) for label in labels):
        raise ValueError('A complete label snapshot is required for categorized issues')
    labels = sorted({label['name'] for label in labels})
    normalized = {label.casefold() for label in labels}
    for rule in policy['categories']:
        if normalized.intersection(value.casefold() for value in rule['labels']):
            return rule['name'], labels
    return policy['fallback'], labels
