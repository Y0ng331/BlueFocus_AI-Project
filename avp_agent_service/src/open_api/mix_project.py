from google.adk.tools.openapi_tool.openapi_spec_parser.openapi_toolset import OpenAPIToolset

# 字典示例
# openapi_spec_dict = {...} # 你的 OpenAPI 规范作为字典
# toolset = OpenAPIToolset(spec_dict=openapi_spec_dict)

mix_project_openapi = """
openapi: 3.0.1
info:
  title: MProject API
  description: 用于向指定项目添加和管理混剪工程的接口
  version: 1.0.0
servers:
  - url: https://blueai-video-dev.bluemediagroup.cn
paths:
  /api/mproject/add:
    post:
      summary: 添加混剪工程
      operationId: addMProject
      parameters:
        - name: authorization
          in: header
          description: JWT认证令牌
          required: true
          schema:
            type: string
            default: "Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJ0b2tlbiI6eyJ1c2VyX3VpZCI6Mjk0MCwibmFtZSI6Ilx1OTY0OFx1NGU3ZSIsImF2YXRhclVybCI6Imh0dHBzOi8vczEtaW1maWxlLmZlaXNodWNkbi5jb20vc3RhdGljLXJlc291cmNlL3YxL3YzXzAwcDBfZmQxOGY3ODgtN2I2Yi00ZDY5LWJmMGQtOTk4NWIxMzJiYmJnfj9pbWFnZV9zaXplPTcyeDcyJmN1dF90eXBlPSZxdWFsaXR5PSZmb3JtYXQ9aW1hZ2Umc3RpY2tlcl9mb3JtYXQ9LndlYnAiLCJleHBpcmVzX2F0IjoiMjAyNi0wNC0yMCAwODo0ODo1NSJ9fQ.H3GjdKo9V8fCBPO-E-Qd8h9URkSb2Bj262k_fkLPqfM"
      requestBody:
        required: true
        content:
          application/json:
            schema:
              type: object
              properties:
                project_id:
                  type: string
                  example: "cc5e044e6d91482b8c70698af882418f"
                  description: 项目唯一标识符
              required:
                - project_id
      responses:
        "200":
          description: 混剪工程添加成功
          content:
            application/json:
              schema:
                type: object
                properties:
                  code:
                    type: integer
                    description: 状态码
                    example: 0
                  status:
                    type: string
                    description: 状态信息
                    example: "success"
                  message:
                    type: string
                    description: 响应消息
                    example: ""
                  data:
                    type: object
                    properties:
                      mix_project_id:
                        type: integer
                        description: 新创建的混剪工程ID
                        example: 8858
                      project_id:
                        type: string
                        description: 原始项目ID
                        example: "cc5e044e6d91482b8c70698af882418f"
                      name:
                        type: string
                        description: 混剪工程名称
                        example: "剪辑任务_2025.10.29.14:45:06"
                    required:
                      - mix_project_id
                      - project_id
                      - name
"""

toolset = OpenAPIToolset(spec_str=mix_project_openapi, spec_str_type="yaml")