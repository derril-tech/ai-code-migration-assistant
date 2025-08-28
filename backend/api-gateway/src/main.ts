import { NestFactory } from '@nestjs/core';
import { ValidationPipe } from '@nestjs/common';
import { SwaggerModule, DocumentBuilder } from '@nestjs/swagger';
import helmet from 'helmet';
import compression from 'compression';
import { AppModule } from './app.module';

async function bootstrap() {
    const app = await NestFactory.create(AppModule);

    // Security
    app.use(helmet());
    app.use(compression());

    // CORS
    app.enableCors({
        origin: process.env.CORS_ORIGIN || 'http://localhost:3000',
        credentials: true,
    });

    // Validation
    app.useGlobalPipes(
        new ValidationPipe({
            whitelist: true,
            forbidNonWhitelisted: true,
            transform: true,
        }),
    );

    // Global prefix
    app.setGlobalPrefix('v1');

    // Swagger/OpenAPI
    const config = new DocumentBuilder()
        .setTitle('AI Code Migration Assistant API')
        .setDescription('API for automated code migration with RAG and AI assistance')
        .setVersion('1.0')
        .addTag('projects', 'Project management')
        .addTag('plans', 'Migration planning')
        .addTag('codemods', 'Code transformation rules')
        .addTag('builds', 'Build and testing')
        .addTag('pull-requests', 'PR management')
        .addTag('reports', 'Reporting and exports')
        .addBearerAuth()
        .build();

    const document = SwaggerModule.createDocument(app, config);
    SwaggerModule.setup('api', app, document);

    // Request ID middleware
    app.use((req: any, res: any, next: any) => {
        req.id = require('crypto').randomUUID();
        res.setHeader('X-Request-ID', req.id);
        next();
    });

    const port = process.env.PORT || 3001;
    await app.listen(port);
    console.log(`🚀 API Gateway running on: http://localhost:${port}`);
    console.log(`📖 API Docs: http://localhost:${port}/api`);
}

bootstrap();
