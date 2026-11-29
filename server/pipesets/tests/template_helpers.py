import io


def column(name, value_type="string", rule=None):
    return {"name": name, "value_type": value_type, "nullable": False, "rule": rule}


def stored_file(template_storage, template, filename, data, size=None):
    template_storage.get_paginator.return_value.paginate.return_value = [
        {
            "Contents": [
                {
                    "Key": f"{template.id}/{filename}",
                    "Size": len(data) if size is None else size,
                }
            ]
        }
    ]
    body = io.BytesIO(data)
    template_storage.get_object.return_value = {"Body": body}
    return body
