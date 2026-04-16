# Personal Project WebApp

A simple Node.js and Express personal project packaged with Docker.

## Tech Stack

- Node.js
- Express
- Docker

## Project Structure

- Dockerfile
- package.json
- server.js
- public/index.html

## AWS Deployment Guide (No Command Snippets)

This project is best deployed on AWS by using Amazon ECR for container storage and Amazon ECS Fargate for running the container.

### 1. Prepare AWS Account

- Create or use an AWS account.
- Create an IAM user or role with access to ECR, ECS, CloudWatch Logs, and networking resources.
- Choose your AWS region.

### 2. Create a Container Repository in ECR

- Open Amazon ECR in the AWS Console.
- Create a private repository for this app, for example personal-project-webapp.
- Note the repository URI shown by AWS.

### 3. Build and Push Your Docker Image

- Build your Docker image from this project.
- Authenticate Docker to your ECR registry.
- Tag your image using the ECR repository URI.
- Push the tagged image to ECR.

### 4. Create an ECS Cluster

- Open Amazon ECS.
- Create a new cluster using the Fargate option.
- Keep default settings unless you need custom networking.

### 5. Create an ECS Task Definition

- Create a new task definition for Fargate.
- Set the container image to the ECR image URI.
- Set container port to 8000.
- Add CloudWatch log configuration for easier troubleshooting.
- Allocate CPU and memory suitable for a small app.

### 6. Create an ECS Service

- Create a service from the task definition.
- Choose desired task count (start with one).
- Select your VPC and subnets.
- Attach a security group that allows inbound traffic to your app port, usually through a load balancer.

### 7. Add a Load Balancer (Recommended)

- Create or attach an Application Load Balancer.
- Configure a listener for HTTP on port 80.
- Point the target group to your ECS service tasks on port 8000.
- Use health checks to confirm the container is running.

### 8. Verify Deployment

- Wait for ECS tasks to become healthy.
- Open the load balancer DNS name in your browser.
- Confirm the personal project page loads.

### 9. Update Workflow

- For each change, rebuild the image and push a new version to ECR.
- Update the ECS service to use the latest task definition revision.
- ECS will roll out the new container version.

## Notes

- The app serves static content from public/index.html.
- If you need HTTPS, attach an ACM certificate to the load balancer listener.
- For lower cost and simple testing, you can also deploy this container on a single EC2 instance with Docker.
