{#
  Use the folder's +schema as the dataset name as-is (staging, marts, ref),
  instead of dbt's default "<target_schema>_<custom_schema>". Keeps dataset
  names matching the ones Terraform creates.
#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {{ custom_schema_name | trim if custom_schema_name else target.schema }}
{%- endmacro %}
