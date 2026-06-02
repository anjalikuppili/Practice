from django.urls import path
from . import views

urlpatterns = [

    # ==================================================
    # ALIAS URLS (USED IN CONTEXT PROCESSOR MENU)
    # ==================================================
    path("employee_chat/", views.chat_home, name="employee_chat"),
    path("manager_chat/", views.chat_home, name="manager_chat"),
    path("telecaller_chat/", views.chat_home, name="telecaller_chat"),
    path("trainee_chat/", views.chat_home, name="trainee_chat"),
    path("group_chat/", views.chat_home, name="group_chat"),   # default group page


    # ==================================================
    # MAIN CHAT HOME (WHATSAPP STYLE)
    # ==================================================
    path("chat/", views.chat_home, name="chat_home"),


    # ==================================================
    # PRIVATE CHAT
    # ==================================================
    path("chat/<int:user_id>/", views.private_chat, name="private_chat"),


    # ==================================================
    # GROUP CHAT ROOM
    # ==================================================
    path("chat/group/<str:room_key>/", views.group_chat, name="group_chat_room"),


    # ==================================================
    # CREATE GROUP
    # ==================================================
    path("chat/create-group/", views.create_group, name="create_group"),
    path("chat/add-members/", views.add_group_members, name="add_group_members"),
    path("chat/edit-group-name/", views.edit_group_name, name="edit_group_name"),
    path("chat/edit-group-icon/", views.edit_group_icon, name="edit_group_icon"),
    path("chat/remove-group-member/", views.remove_group_member, name="remove_group_member"),
    path("chat/leave-group/", views.leave_group, name="leave_group"),
    path("chat/clear-chat/", views.clear_chat_for_me, name="clear_chat_for_me"),
    path("chat/pin-chat/", views.pin_chat, name="pin_chat"),
    path("chat/unpin-chat/", views.unpin_chat, name="unpin_chat"),
    path("chat/pin-message/", views.pin_message, name="pin_message"),
    path("chat/unpin-message/", views.unpin_message, name="unpin_message"),


    # ==================================================
    # UPLOAD FILE
    # ==================================================
    path("chat/upload-file/", views.upload_chat_file, name="upload_chat_file"),
    path("chat/message-info/<int:message_ref>/", views.chat_message_info, name="chat_message_info"),
    path("chat/unread-counts/", views.chat_unread_counts, name="chat_unread_counts"),
    path("chat/presence/", views.chat_presence_snapshot, name="chat_presence_snapshot"),
    path("chat/forward-message/", views.forward_chat_message, name="forward_chat_message"),

    # ==================================================
    # 180 days retension policy
    # ==================================================
    path(
        "archived/<str:room_key>/",
        views.archived_messages,
        name="archived_messages"
    ),
]
