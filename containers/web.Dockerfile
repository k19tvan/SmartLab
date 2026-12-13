FROM nginx:alpine
COPY containers/nginx.conf /etc/nginx/conf.d/default.conf
COPY web_demo/web/camera_viewer/*.html web_demo/web/camera_viewer/*.js web_demo/web/camera_viewer/*.css /usr/share/nginx/html/
COPY web_demo/web/camera_viewer/assets/ /usr/share/nginx/html/assets/
EXPOSE 8080
