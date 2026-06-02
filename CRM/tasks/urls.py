from django.urls import path
    
from .views import add_task, add_project, project_list, delete_project, edit_project,task_list, edit_task, delete_task,update_review,add_remark,list_task,task_report,add_trainee_task,trainee_tasks,update_trainee_review, add_telecaller_task,telecaller_tasks,delete_trainee_task,update_telecaller_review,delete_telecaller_task,mark_seen,get_task_remarks,send_task_remark

urlpatterns = [
    path('add/', add_task, name='add_task'),

    #trainee tasks 
    path('add-trainee-task/', add_trainee_task, name='add_trainee_task'),
    path('traineetasks/',trainee_tasks, name='trainee_tasks'),
    path("trainee/task/review/<int:task_id>/",update_trainee_review, name="update_trainee_review"),
    path("delete-trainee-task/<int:task_id>/", delete_trainee_task, name="delete_trainee_task"),
 
    #telecaller tasks
    path('telecaller-tasks/', add_telecaller_task, name='add_telecaller_task'), #admin
    path('telecallertasks/', telecaller_tasks, name='telecaller_tasks'),
    path("update-telecaller-review/<int:task_id>/",update_telecaller_review,name="update_telecaller_review"),
    path("delete-telecaller-task/<int:task_id>/", delete_telecaller_task, name="delete_telecaller_task"),
    
    
    path("add-project/", add_project, name="add_project"),
   

     
    path('projects/', project_list, name='project_list'),
    path('projects/delete/<int:project_id>/', delete_project, name='delete_project'),
    path('projects/edit/<int:project_id>/', edit_project, name='edit_project'),
    path('tasks/', task_list, name='task_list'),
    path("tasks/<int:pk>/update_review/", update_review, name="update_review"),
    path('add-remark/<int:task_id>/', add_remark, name='add_remark'),

    path('tasks/edit/<int:task_id>/', edit_task, name='edit_task'),
    path('tasks/delete/<int:task_id>/', delete_task, name='delete_task'),
    path('emp-list-task/', list_task, name='list_task'),  
    path('list-task/', list_task, name='list_task'), 
    path('mark-seen/<int:task_id>/', mark_seen, name='mark_seen'),
    


   
    path('admin-leads-project-closing-report/',task_report,name='Leads/Project Closing Report'),

    path('task/<int:task_id>/remarks/', get_task_remarks),
    path('task/<int:task_id>/send-remark/', send_task_remark),
]
